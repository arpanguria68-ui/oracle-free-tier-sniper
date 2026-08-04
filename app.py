import os
import time
import random
import threading
import requests
from datetime import datetime
from flask import Flask, jsonify
import oci
from oci.exceptions import ServiceError

app = Flask(__name__)

# Keep track of state for the web UI
state = {
    "status": "Starting...",
    "start_time": time.time(),
    "attempts": 0,
    "fails": 0,
    "false_starts": 0,
    "success": 0,
    "logs": []
}

def send_telegram(message):
    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    if not bot_token or not chat_id:
        return
    try:
        url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
        payload = {"chat_id": chat_id, "text": message, "parse_mode": "HTML"}
        requests.post(url, json=payload, timeout=10)
    except Exception as e:
        print(f"Failed to send Telegram message: {e}")

def add_log(msg, level="info"):
    global state
    print(msg, flush=True)
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    color_class = "info"
    if level == "error": color_class = "error"
    elif level == "warning": color_class = "warning"
    elif level == "success": color_class = "success"
        
    log_line = f'<span class="time">[{timestamp}]</span> <span class="{color_class}">{msg}</span>'
    state["logs"].insert(0, log_line)
    
    if len(state["logs"]) > 100:
        state["logs"].pop()

def snipe_loop():
    global state
    
    compartment_id = os.environ.get("OCI_COMPARTMENT_ID")
    subnet_id = os.environ.get("OCI_SUBNET_ID")
    image_id = os.environ.get("OCI_IMAGE_ID")
    availability_domain = os.environ.get("OCI_AVAILABILITY_DOMAIN", "kIeE:AP-MUMBAI-1-AD-1")
    shape = os.environ.get("OCI_SHAPE", "VM.Standard.A1.Flex")
    ocpus = float(os.environ.get("OCI_OCPUS", "2.0"))
    memory_in_gbs = float(os.environ.get("OCI_MEMORY_IN_GBS", "12.0"))
    retry_delay = int(os.environ.get("RETRY_DELAY_SECONDS", "120"))
    
    if not all([compartment_id, subnet_id, image_id]):
        err_msg = "Missing required Environment Variables (OCI_COMPARTMENT_ID, OCI_SUBNET_ID, OCI_IMAGE_ID)"
        add_log(err_msg, "error")
        return

    try:
        config = {
            "user": os.environ["OCI_USER"],
            "fingerprint": os.environ["OCI_FINGERPRINT"],
            "tenancy": os.environ["OCI_TENANCY"],
            "region": os.environ["OCI_REGION"],
            "key_file": os.environ.get("OCI_KEY_FILE", "/etc/secrets/oci_api_key.pem")
        }
        compute_client = oci.core.ComputeClient(config)
        add_log("Authenticated to Oracle! Beginning 24/7 snipe loop...", "success")
        send_telegram("🤖 <b>Oracle A1 Sniper Started</b>%0A%0AThe bot has successfully authenticated and is now sniping 24/7.")
    except Exception as e:
        add_log(f"Failed to initialize OCI client. Check your OCI_ Env Vars: {str(e)}", "error")
        send_telegram(f"❌ <b>Oracle Sniper Error</b>%0A%0AFailed to initialize OCI client: {str(e)}")
        return

    while True:
        state["attempts"] += 1
        fault_domain = f"FAULT-DOMAIN-{random.randint(1, 3)}"
        
        add_log(f"🔄 Attempt #{state['attempts']}: Trying to create instance in {fault_domain}...", "info")
        
        try:
            instance_details = oci.core.models.LaunchInstanceDetails(
                compartment_id=compartment_id,
                availability_domain=availability_domain,
                fault_domain=fault_domain,
                shape=shape,
                shape_config=oci.core.models.LaunchInstanceShapeConfigDetails(
                    ocpus=ocpus,
                    memory_in_gbs=memory_in_gbs
                ),
                create_vnic_details=oci.core.models.CreateVnicDetails(
                    subnet_id=subnet_id,
                    assign_public_ip=True
                ),
                source_details=oci.core.models.InstanceSourceViaImageDetails(
                    image_id=image_id
                ),
                display_name="oracle-free-tier-vm"
            )
            
            response = compute_client.launch_instance(instance_details)
            instance_id = response.data.id
            
            add_log(f"⏳ API Success! Waiting 60 seconds to verify {instance_id}...", "warning")
            time.sleep(60)
            
            instance = compute_client.get_instance(instance_id).data
            if instance.lifecycle_state in ["TERMINATING", "TERMINATED"]:
                state["false_starts"] += 1
                add_log("😭 False Start! Oracle terminated it immediately. Sleeping 5 mins...", "error")
                time.sleep(300)
                continue
                
            state["success"] += 1
            add_log(f"✅ SUCCESS! SERVER IS SECURE! State: {instance.lifecycle_state}", "success")
            
            public_ip = "Check Oracle Console"
            try:
                vnic_attachments = compute_client.list_vnic_attachments(compartment_id, instance_id=instance_id).data
                if vnic_attachments:
                    vnic_client = oci.core.VirtualNetworkClient(config)
                    vnic = vnic_client.get_vnic(vnic_attachments[0].vnic_id).data
                    if vnic.public_ip:
                        public_ip = vnic.public_ip
            except:
                pass

            send_telegram(f"🎉 <b>SUCCESS! SERVER CREATED!</b> 🎉%0A%0A✅ Your Oracle Cloud Free Tier instance has been successfully provisioned!%0A%0A🌐 Public IP: {public_ip}%0A🆔 Instance ID: {instance_id}%0A%0AShutting down loop to prevent duplicates.")
            add_log("Shutting down loop to prevent creating duplicates.", "success")
            break
            
        except ServiceError as e:
            state["fails"] += 1
            if e.status == 429 or "TooManyRequests" in e.message:
                rate_limit_delay = int(os.environ.get("RATE_LIMIT_DELAY_SECONDS", "300"))
                add_log(f"❌ Rate Limit hit (429). Sleeping {rate_limit_delay} seconds to prevent ban...", "error")
                time.sleep(rate_limit_delay)
            else:
                add_log(f"❌ Capacity Error: {e.message}. Sleeping {retry_delay} seconds...", "error")
                time.sleep(retry_delay)
        except Exception as e:
            state["fails"] += 1
            add_log(f"❌ Unexpected Error: {str(e)}. Sleeping {retry_delay} seconds...", "error")
            time.sleep(retry_delay)

thread_started = False

@app.route("/api/state")
def api_state():
    uptime_seconds = int(time.time() - state["start_time"])
    d, remainder = divmod(uptime_seconds, 86400)
    h, remainder = divmod(remainder, 3600)
    m, s = divmod(remainder, 60)
    
    uptime_str = f"{d}d {h}h {m}m {s}s"
    if d == 0:
        uptime_str = f"{h}h {m}m {s}s"

    response = state.copy()
    response["uptime"] = uptime_str
    return jsonify(response)

@app.route("/")
def index():
    global thread_started
    if not thread_started:
        t = threading.Thread(target=snipe_loop, daemon=True)
        t.start()
        thread_started = True

    return """<!DOCTYPE html>
<html>
<head>
    <title>Oracle Free Tier Sniper | AI Edition</title>
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600;800&family=JetBrains+Mono:wght@400;600&display=swap" rel="stylesheet">
    <style>
        :root {
            --bg-color: #050505;
            --panel-bg: #111111;
            --border-color: #222222;
            --text-main: #EAEAEA;
            --text-muted: #888888;
            --accent-blue: #3b82f6;
            --accent-green: #10b981;
            --accent-red: #ef4444;
            --accent-yellow: #f59e0b;
        }
        body { 
            font-family: 'Inter', -apple-system, sans-serif;
            padding: 40px 20px; 
            background-color: var(--bg-color); 
            color: var(--text-main); 
            margin: 0; 
            background-image: radial-gradient(circle at 50% 0%, rgba(59, 130, 246, 0.1), transparent 50%);
        }
        .container { max-width: 1000px; margin: 0 auto; position: relative; }
        
        .github-btn {
            position: absolute;
            top: -20px;
            right: 0;
            background: #ffffff;
            color: #000000;
            text-decoration: none;
            padding: 8px 16px;
            border-radius: 20px;
            font-weight: 600;
            font-size: 13px;
            transition: all 0.2s ease;
            display: flex;
            align-items: center;
            gap: 6px;
            box-shadow: 0 4px 14px 0 rgba(255, 255, 255, 0.1);
        }
        .github-btn:hover {
            transform: translateY(-2px);
            box-shadow: 0 6px 20px rgba(255, 255, 255, 0.2);
        }
        .github-btn svg { width: 16px; height: 16px; fill: currentColor; }

        h1 { 
            text-align: center; 
            margin-bottom: 20px; 
            font-weight: 800; 
            letter-spacing: -0.5px;
            font-size: 32px;
            background: linear-gradient(to right, #ffffff, #888888);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
        }

        /* Mascot Styles */
        .mascot-container {
            display: flex;
            align-items: center;
            justify-content: center;
            gap: 15px;
            margin-bottom: 40px;
            height: 60px;
        }
        .mascot {
            font-size: 40px;
        }
        .mascot-gif {
            height: 60px;
            border-radius: 8px;
            display: none;
        }
        .speech-bubble {
            background: var(--panel-bg);
            border: 1px solid var(--border-color);
            padding: 10px 16px;
            border-radius: 8px;
            font-size: 14px;
            color: var(--text-muted);
        }

        .stats-grid { 
            display: grid; 
            grid-template-columns: repeat(5, 1fr); 
            gap: 15px; 
            margin-bottom: 30px; 
        }
        .stat-box { 
            background: var(--panel-bg);
            padding: 24px 15px; 
            border-radius: 12px; 
            text-align: center; 
            border: 1px solid var(--border-color); 
            transition: transform 0.2s;
        }
        .stat-box:hover { 
            transform: translateY(-2px); 
            border-color: #333333; 
        }
        .stat-value { font-size: 28px; font-weight: 800; margin-bottom: 5px; font-family: 'JetBrains Mono', monospace; }
        .stat-label { font-size: 11px; text-transform: uppercase; letter-spacing: 0.5px; color: var(--text-muted); font-weight: 600; }
        
        .terminal { 
            background: var(--panel-bg); 
            padding: 20px; 
            border-radius: 12px; 
            border: 1px solid var(--border-color);
            font-family: 'JetBrains Mono', monospace;
            font-size: 13px; 
            height: 450px; 
            overflow-y: auto; 
            scroll-behavior: smooth;
            box-shadow: inset 0 2px 10px rgba(0,0,0,0.5);
        }
        .terminal::-webkit-scrollbar { width: 6px; }
        .terminal::-webkit-scrollbar-track { background: transparent; }
        .terminal::-webkit-scrollbar-thumb { background: #333; border-radius: 3px; }
        
        .log-line { 
            margin-bottom: 10px; 
            line-height: 1.6; 
            animation: fadeIn 0.3s ease-out forwards;
            opacity: 0;
            transform: translateY(5px);
        }
        @keyframes fadeIn {
            to { opacity: 1; transform: translateY(0); }
        }
        
        .success { color: var(--accent-green); }
        .error { color: var(--accent-red); }
        .warning { color: var(--accent-yellow); }
        .info { color: var(--text-main); }
        .time { color: var(--text-muted); margin-right: 12px; }

        .footer {
            margin-top: 40px;
            text-align: center;
            font-size: 12px;
            color: var(--text-muted);
        }
        .footer a {
            color: var(--text-muted);
            text-decoration: underline;
        }
        .footer a:hover {
            color: var(--text-main);
        }
        
        @media (max-width: 768px) {
            .stats-grid { grid-template-columns: repeat(2, 1fr); }
            .stat-box:first-child { grid-column: 1 / -1; }
            .github-btn { position: relative; display: table; margin: 0 auto 20px auto; top: 0; }
            h1 { font-size: 24px; }
            .mascot-container { flex-direction: column; gap: 10px; height: auto; }
        }
    </style>
</head>
<body>
    <div class="container">
        <a href="https://github.com/palpavasiya/oracle-free-tier-sniper" target="_blank" class="github-btn">
            <svg viewBox="0 0 16 16"><path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 8c0-4.42-3.58-8-8-8z"></path></svg>
            Star on GitHub
        </a>
        
        <h1>Oracle Free Tier Sniper</h1>

        <div class="mascot-container">
            <div class="mascot" id="mascot-idle">💻🐱</div>
            <img class="mascot-gif" id="mascot-active" src="https://media.giphy.com/media/JIX9t2j0ZTN9S/giphy.gif" alt="Typing Cat">
            <div class="speech-bubble" id="speech-bubble">Monitoring Oracle Mainframe API...</div>
        </div>
        
        <div class="stats-grid">
            <div class="stat-box"><div class="stat-value" id="val-uptime" style="color: var(--text-main);">--</div><div class="stat-label">Uptime</div></div>
            <div class="stat-box"><div class="stat-value" id="val-attempts" style="color: var(--accent-blue);">--</div><div class="stat-label">Total Attempts</div></div>
            <div class="stat-box"><div class="stat-value error" id="val-fails">--</div><div class="stat-label">API Fails</div></div>
            <div class="stat-box"><div class="stat-value warning" id="val-false">--</div><div class="stat-label">False Starts</div></div>
            <div class="stat-box"><div class="stat-value success" id="val-success">--</div><div class="stat-label">Successes</div></div>
        </div>

        <div class="terminal" id="terminal">
            <div class="log-line" style="color:#858585;">[SYSTEM] Initializing connection to Oracle Cloud...</div>
        </div>
        
        <div class="footer">
            ⚠️ <strong>EDUCATIONAL PURPOSES ONLY.</strong> By using this software, you agree to the <a href="https://github.com/palpavasiya/oracle-free-tier-sniper/blob/main/DISCLAIMER.md" target="_blank">Legal Disclaimer</a>. The creator is not responsible for any Oracle account suspensions or liability.
        </div>
    </div>

    <script>
        let lastLogCount = 0;
        const mascotIdle = document.getElementById('mascot-idle');
        const mascotActive = document.getElementById('mascot-active');
        const speechBubble = document.getElementById('speech-bubble');
        
        const hackerPhrases = [
            "Sending launch request to Oracle API...",
            "Validating capacity in Fault Domain...",
            "Executing autonomous provisioning protocol...",
            "Bypassing Out of Capacity limitations...",
            "Analyzing API response headers...",
            "Initiating compute node handshake...",
            "Rerouting traffic through availability zones..."
        ];

        async function fetchState() {
            try {
                const response = await fetch('/api/state');
                const state = await response.json();
                
                // Update stats
                document.getElementById('val-uptime').innerText = state.uptime;
                document.getElementById('val-attempts').innerText = state.attempts;
                document.getElementById('val-fails').innerText = state.fails;
                document.getElementById('val-false').innerText = state.false_starts;
                document.getElementById('val-success').innerText = state.success;

                // Update logs if there are new ones
                if (state.logs.length !== lastLogCount && lastLogCount !== 0) {
                    // Trigger Mascot Typing Animation
                    mascotIdle.style.display = 'none';
                    mascotActive.style.display = 'block';
                    speechBubble.innerText = hackerPhrases[Math.floor(Math.random() * hackerPhrases.length)];
                    
                    setTimeout(() => {
                        mascotActive.style.display = 'none';
                        mascotIdle.style.display = 'block';
                        speechBubble.innerText = "Monitoring API...";
                    }, 1500);
                    
                    const terminal = document.getElementById('terminal');
                    terminal.innerHTML = state.logs.map((log, index) => {
                        const delay = index * 0.05;
                        return `<div class="log-line" style="animation-delay: ${delay}s">${log}</div>`;
                    }).join('');
                    
                } else if (lastLogCount === 0) {
                    // Initial load
                    const terminal = document.getElementById('terminal');
                    terminal.innerHTML = state.logs.map((log) => `<div class="log-line">${log}</div>`).join('');
                }
                
                lastLogCount = state.logs.length;
            } catch (error) {
                console.error("Failed to fetch state:", error);
            }
        }

        fetchState();
        setInterval(fetchState, 2000);
    </script>
</body>
</html>"""

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)

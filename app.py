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
    
    # Add color classes based on level
    color_class = "info"
    if level == "error": color_class = "error"
    elif level == "warning": color_class = "warning"
    elif level == "success": color_class = "success"
        
    log_line = f'<span class="time">[{timestamp}]</span> <span class="{color_class}">{msg}</span>'
    state["logs"].insert(0, log_line)
    
    # Keep only the last 100 logs to prevent memory leaks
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
                add_log(f"❌ Rate Limit hit (429). Sleeping {retry_delay} seconds...", "error")
                time.sleep(retry_delay)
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
    <title>Oracle Free Tier Sniper</title>
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <link href="https://fonts.googleapis.com/css2?family=Fira+Code:wght@400;700&family=Orbitron:wght@700&display=swap" rel="stylesheet">
    <style>
        :root {
            --neon-blue: #00f3ff;
            --neon-pink: #ff00ff;
            --dark-bg: #090a0f;
            --glass-bg: rgba(16, 18, 27, 0.6);
            --glass-border: rgba(0, 243, 255, 0.2);
        }
        body { 
            font-family: 'Fira Code', monospace; 
            padding: 20px; 
            background-color: var(--dark-bg); 
            color: #d4d4d4; 
            margin: 0; 
            background-image: 
                radial-gradient(circle at 15% 50%, rgba(0, 243, 255, 0.05), transparent 25%),
                radial-gradient(circle at 85% 30%, rgba(255, 0, 255, 0.05), transparent 25%);
        }
        .container { max-width: 1000px; margin: 0 auto; position: relative; }
        
        .github-btn {
            position: absolute;
            top: 0;
            right: 0;
            background: linear-gradient(45deg, var(--neon-blue), var(--neon-pink));
            color: #fff;
            text-decoration: none;
            padding: 10px 20px;
            border-radius: 4px;
            font-family: 'Orbitron', sans-serif;
            font-weight: bold;
            font-size: 14px;
            box-shadow: 0 0 15px rgba(0,243,255,0.4);
            transition: all 0.3s ease;
            display: flex;
            align-items: center;
            gap: 8px;
        }
        .github-btn:hover {
            box-shadow: 0 0 25px rgba(255,0,255,0.6);
            transform: translateY(-2px);
        }
        .github-btn svg { width: 18px; height: 18px; fill: currentColor; }

        h1 { 
            font-family: 'Orbitron', sans-serif;
            color: #ffffff; 
            text-align: center; 
            margin-bottom: 20px; 
            font-weight: 800; 
            letter-spacing: 2px;
            text-shadow: 0 0 10px var(--neon-blue), 0 0 20px var(--neon-blue);
            margin-top: 40px;
        }

        /* Mascot Styles */
        .mascot-container {
            display: flex;
            align-items: center;
            justify-content: center;
            gap: 20px;
            margin-bottom: 30px;
            height: 60px;
        }
        .mascot {
            font-size: 48px;
            filter: drop-shadow(0 0 10px var(--neon-pink));
            transition: transform 0.1s;
        }
        .speech-bubble {
            background: var(--glass-bg);
            border: 1px solid var(--neon-pink);
            padding: 10px 20px;
            border-radius: 20px;
            font-family: 'Orbitron', sans-serif;
            font-size: 14px;
            color: #fff;
            box-shadow: 0 0 15px rgba(255,0,255,0.2);
            position: relative;
        }
        .speech-bubble::before {
            content: '';
            position: absolute;
            left: -10px;
            top: 50%;
            transform: translateY(-50%);
            border-width: 5px 10px 5px 0;
            border-style: solid;
            border-color: transparent var(--neon-pink) transparent transparent;
        }
        .typing-furious {
            animation: furious 0.1s infinite;
        }
        @keyframes furious {
            0% { transform: translate(0, 0) rotate(0deg); }
            25% { transform: translate(-2px, 2px) rotate(-5deg); }
            50% { transform: translate(2px, -2px) rotate(5deg); }
            75% { transform: translate(-2px, -2px) rotate(-5deg); }
            100% { transform: translate(2px, 2px) rotate(5deg); }
        }

        .stats-grid { 
            display: grid; 
            grid-template-columns: repeat(5, 1fr); 
            gap: 20px; 
            margin-bottom: 30px; 
        }
        .stat-box { 
            background: var(--glass-bg);
            backdrop-filter: blur(10px);
            padding: 20px 10px; 
            border-radius: 8px; 
            text-align: center; 
            border: 1px solid var(--glass-border); 
            box-shadow: 0 8px 32px 0 rgba(0, 0, 0, 0.37);
            transition: transform 0.2s;
        }
        .stat-box:hover { transform: translateY(-5px); border-color: var(--neon-pink); box-shadow: 0 0 15px rgba(255,0,255,0.2); }
        .stat-value { font-size: 28px; font-weight: bold; margin-bottom: 5px; }
        .stat-label { font-size: 11px; text-transform: uppercase; letter-spacing: 1px; color: #a1a1aa; font-weight: 600; }
        
        .terminal-container {
            position: relative;
            padding: 1px;
            background: linear-gradient(180deg, var(--neon-blue) 0%, transparent 50%, var(--neon-pink) 100%);
            border-radius: 8px;
            box-shadow: 0 0 20px rgba(0, 243, 255, 0.1);
        }
        .terminal { 
            background: rgba(5, 5, 10, 0.95); 
            padding: 20px; 
            border-radius: 8px; 
            font-size: 13px; 
            height: 400px; 
            overflow-y: auto; 
            scroll-behavior: smooth;
        }
        .terminal::-webkit-scrollbar { width: 8px; }
        .terminal::-webkit-scrollbar-track { background: rgba(0,0,0,0.5); border-radius: 4px; }
        .terminal::-webkit-scrollbar-thumb { background: var(--glass-border); border-radius: 4px; }
        
        .log-line { 
            margin-bottom: 8px; 
            line-height: 1.5; 
            animation: slideIn 0.3s ease-out forwards;
            opacity: 0;
            transform: translateX(-10px);
        }
        @keyframes slideIn {
            to { opacity: 1; transform: translateX(0); }
        }
        
        .success { color: #4ade80; text-shadow: 0 0 5px rgba(74, 222, 128, 0.5); }
        .error { color: #ff2a2a; text-shadow: 0 0 5px rgba(255, 42, 42, 0.5); }
        .warning { color: #facc15; }
        .info { color: var(--neon-blue); }
        .time { color: #6b7280; margin-right: 10px; }
        
        @media (max-width: 768px) {
            .stats-grid { grid-template-columns: repeat(2, 1fr); }
            .stat-box:first-child { grid-column: 1 / -1; }
            .github-btn { position: relative; display: table; margin: 0 auto 20px auto; }
            h1 { margin-top: 10px; font-size: 24px; }
            .mascot-container { flex-direction: column; gap: 10px; height: auto; margin-bottom: 20px; }
            .speech-bubble::before { display: none; }
        }
    </style>
</head>
<body>
    <div class="container">
        <a href="https://github.com/palpavasiya/oracle-free-tier-sniper" target="_blank" class="github-btn">
            <svg viewBox="0 0 16 16"><path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 8c0-4.42-3.58-8-8-8z"></path></svg>
            Star on GitHub
        </a>
        
        <h1>⚡ ORACLE SNIPER_</h1>

        <div class="mascot-container">
            <div class="mascot" id="mascot">🐱‍💻</div>
            <div class="speech-bubble" id="speech-bubble">Initializing Oracle Mainframe...</div>
        </div>
        
        <div class="stats-grid">
            <div class="stat-box"><div class="stat-value" id="val-uptime" style="color: #a78bfa;">--</div><div class="stat-label">Uptime</div></div>
            <div class="stat-box"><div class="stat-value" id="val-attempts" style="color: var(--neon-blue);">--</div><div class="stat-label">Total Attempts</div></div>
            <div class="stat-box"><div class="stat-value error" id="val-fails">--</div><div class="stat-label">API Fails</div></div>
            <div class="stat-box"><div class="stat-value warning" id="val-false">--</div><div class="stat-label">False Starts</div></div>
            <div class="stat-box"><div class="stat-value success" id="val-success">--</div><div class="stat-label">Successes</div></div>
        </div>

        <div class="terminal-container">
            <div class="terminal" id="terminal">
                <div class="log-line" style="color:#858585;">[SYSTEM] Initializing connection to Oracle Cloud...</div>
            </div>
        </div>
    </div>

    <script>
        let lastLogCount = 0;
        const mascot = document.getElementById('mascot');
        const speechBubble = document.getElementById('speech-bubble');
        
        const hackerPhrases = [
            "Bashing Oracle's API doors down! 🔨",
            "Stealing capacity from FD-1... 🥷",
            "OVERRIDING MAINFRAME... 💻",
            "Injecting 2.0 OCPUs payload... 💉",
            "GOGOGOGO! DON'T STOP! 🔥",
            "Oracle says no. We say YES. 🏴‍☠️",
            "Rerouting traffic through Mumbai... 🌍",
            "Come on, give us the server! 🙏"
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
                    // Trigger Mascot Animation
                    mascot.classList.add('typing-furious');
                    speechBubble.innerText = hackerPhrases[Math.floor(Math.random() * hackerPhrases.length)];
                    
                    setTimeout(() => {
                        mascot.classList.remove('typing-furious');
                    }, 1000);
                    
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

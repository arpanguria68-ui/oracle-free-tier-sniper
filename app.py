import os
import time
import random
import threading
import requests
from datetime import datetime
from flask import Flask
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
        
    log_line = f'<span style="color: #858585;">[{timestamp}]</span> <span class="{color_class}">{msg}</span>'
    state["logs"].insert(0, log_line)
    
    # Keep only the last 100 logs to prevent memory leaks
    if len(state["logs"]) > 100:
        state["logs"].pop()

def snipe_loop():
    global state
    
    # Extract Configuration from Environment Variables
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
            
            # Extract IP if available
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

@app.route("/")
def index():
    global thread_started
    if not thread_started:
        t = threading.Thread(target=snipe_loop, daemon=True)
        t.start()
        thread_started = True

    # Calculate Uptime
    uptime_seconds = int(time.time() - state["start_time"])
    d, remainder = divmod(uptime_seconds, 86400)
    h, remainder = divmod(remainder, 3600)
    m, s = divmod(remainder, 60)
    
    uptime_str = f"{d}d {h}h {m}m {s}s"
    if d == 0:
        uptime_str = f"{h}h {m}m {s}s"

    logs_html = "".join(f'<div class="log-line">{log}</div>' for log in state['logs'])

    return f"""
    <html>
        <head>
            <title>Oracle Free Tier Sniper</title>
            <style>
                body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; padding: 20px; background-color: #1e1e1e; color: #d4d4d4; margin: 0; }}
                .container {{ max-width: 1000px; margin: 0 auto; }}
                h1 {{ color: #ffffff; text-align: center; margin-bottom: 30px; font-weight: 800; letter-spacing: 1px; }}
                .stats-grid {{ display: grid; grid-template-columns: repeat(5, 1fr); gap: 15px; margin-bottom: 25px; }}
                .stat-box {{ background: #2d2d2d; padding: 20px 10px; border-radius: 8px; text-align: center; border: 1px solid #404040; box-shadow: 0 4px 6px rgba(0,0,0,0.3); }}
                .stat-value {{ font-size: 28px; font-weight: bold; margin-bottom: 5px; }}
                .stat-label {{ font-size: 11px; text-transform: uppercase; letter-spacing: 1px; color: #a1a1aa; font-weight: 600; }}
                .terminal {{ background: #000000; padding: 20px; border-radius: 8px; font-family: "SFMono-Regular", Consolas, "Liberation Mono", Menlo, Courier, monospace; font-size: 13px; height: 500px; overflow-y: auto; border: 1px solid #404040; box-shadow: inset 0 0 10px rgba(0,0,0,0.5); }}
                .log-line {{ margin-bottom: 8px; line-height: 1.4; }}
                .success {{ color: #4ade80; }}
                .error {{ color: #f87171; }}
                .warning {{ color: #facc15; }}
                .info {{ color: #60a5fa; }}
                
                @media (max-width: 768px) {{
                    .stats-grid {{ grid-template-columns: repeat(2, 1fr); }}
                    .stat-box:first-child {{ grid-column: 1 / -1; }}
                }}
            </style>
            <meta name="viewport" content="width=device-width, initial-scale=1">
            <meta http-equiv="refresh" content="30">
        </head>
        <body>
            <div class="container">
                <h1>⚡ Oracle Free Tier Sniper</h1>
                
                <div class="stats-grid">
                    <div class="stat-box"><div class="stat-value" style="color: #a78bfa;">{uptime_str}</div><div class="stat-label">Uptime</div></div>
                    <div class="stat-box"><div class="stat-value" style="color: #60a5fa;">{state['attempts']}</div><div class="stat-label">Total Attempts</div></div>
                    <div class="stat-box"><div class="stat-value error">{state['fails']}</div><div class="stat-label">API Fails</div></div>
                    <div class="stat-box"><div class="stat-value warning">{state['false_starts']}</div><div class="stat-label">False Starts</div></div>
                    <div class="stat-box"><div class="stat-value success">{state['success']}</div><div class="stat-label">Successes</div></div>
                </div>

                <div class="terminal">
                    {logs_html or '<div class="log-line" style="color:#858585;">Waiting for first log...</div>'}
                </div>
            </div>
        </body>
    </html>
    """

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)

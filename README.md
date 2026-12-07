# ⚡ Oracle Cloud Free Tier A1 Sniper (Anti-Ban)

<div align="center">
  <img src="https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white" />
  <img src="https://img.shields.io/badge/Render-46E3B7?style=for-the-badge&logo=render&logoColor=white" />
  <img src="https://img.shields.io/badge/Oracle-F80000?style=for-the-badge&logo=oracle&logoColor=white" />
</div>

## 📖 Overview
A lightweight, lightning-fast Python bot designed to secure **Oracle Cloud "Always Free" ARM (A1.Flex) instances** in regions (like `ap-mumbai-1`) that constantly return the dreaded **"Out of host capacity"** error. 

Instead of running bash scripts via GitHub Actions (which will eventually get your GitHub account suspended for abuse), this project disguises itself as a **Python Flask Web Server**. By deploying this to a free platform like Render.com and using UptimeRobot to ping the website, the bot can run **24/7 in the background completely for free** without triggering abuse filters!

### ✨ Key Features
- **Anti-Ban Architecture:** Runs as a standard Web Service instead of an abusive CI/CD loop.
- **Fault Domain Randomization:** Bypasses the "False Start" glitch where Oracle keeps dropping requests into full Fault Domains (like FD-1) by intelligently randomizing API requests across FD-1, FD-2, and FD-3.
- **Gorgeous Web UI:** View a live-updating dark mode terminal and stats dashboard straight from your phone.
- **Telegram Notifications:** Get a text message the exact second your server is successfully created!

---

## 🚀 How to Deploy on Render

### Step 1: Fork this Repository
Fork this repository to your own GitHub account. **Keep it private** to ensure nobody copies your Environment Variables if you accidentally commit them. (Once you deploy it successfully, you can make the repository public to share with others!)

### Step 2: Deploy to Render.com
1. Create a free account on [Render.com](https://render.com).
2. Click **New +** and select **Web Service**.
3. Connect your GitHub account and select your forked repository.
4. Settings:
   - **Environment:** `Python`
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `gunicorn app:app --workers 1` *(MUST be 1 worker)*
   - **Instance Type:** Free

### Step 3: Configure Environment Variables
In your Render Dashboard, add the following variables under the **Environment** tab. You can find these values in your Oracle Cloud Console or inside your local `~/.oci/config` file.

| Variable | Description | Exact Example |
|----------|-------------|---------|
| `OCI_USER` | Your User OCID | `ocid1.user.oc1..aaaaaaaaxample...` |
| `OCI_TENANCY` | Your Tenancy OCID | `ocid1.tenancy.oc1..aaaaaaaaxample...` |
| `OCI_FINGERPRINT` | Your API Key Fingerprint | `12:34:56:78:90:ab:cd:ef:12:34:56:78:90:ab:cd:ef` |
| `OCI_REGION` | Your Region Name | `ap-mumbai-1` |
| `OCI_COMPARTMENT_ID` | Your Compartment OCID | `ocid1.tenancy.oc1..aaaaaaaaxample...` |
| `OCI_SUBNET_ID` | Your VCN Subnet OCID | `ocid1.subnet.oc1.ap-mumbai-1.aaaaaaaaxample...` |
| `OCI_IMAGE_ID` | OS Image OCID (e.g., Ubuntu) | `ocid1.image.oc1.ap-mumbai-1.aaaaaaaaxample...` |
| `OCI_KEY_FILE` | Path to secret file | `/etc/secrets/oci_api_key.pem` |
| `OCI_SSH_PUBLIC_KEY` | SSH public key put on the new VM (without it you cannot log in) | `ssh-rsa AAAA... you@host` |

#### Optional Variables
| Variable | Description | Example |
|----------|-------------|---------|
| `OCI_BOOT_VOLUME_GBS` | Boot volume size (defaults to 100; Always Free allows 200 GB in total) | `100` |
| `OCI_DISPLAY_NAME` | Name of the new VM (defaults to oracle-free-tier-vm) | `cloak` |
| `OCI_AVAILABILITY_DOMAIN` | (Defaults to Mumbai AD-1) | `kIeE:AP-MUMBAI-1-AD-1` |
| `OCI_SHAPE` | (Defaults to A1.Flex) | `VM.Standard.A1.Flex` |
| `OCI_OCPUS` | (Defaults to 2.0) | `2.0` |
| `OCI_MEMORY_IN_GBS` | (Defaults to 12.0) | `12.0` |
| `TELEGRAM_BOT_TOKEN` | Your Telegram Bot Token | `123456:ABC-DEF1234ghIkl-zyx57W2v1u123ew11` |
| `TELEGRAM_CHAT_ID` | Your Telegram Chat ID | `123456789` |

### Step 4: Upload your Private Key (CRITICAL)
**Never commit your `.pem` key to GitHub!** Instead:
1. In Render, go to the **Secret Files** tab.
2. Click **Add Secret File**.
3. **Filename:** `oci_api_key.pem`
4. **Contents:** Paste the contents of your **unencrypted** Oracle private key (`~/.oci/oci_api_key_unencrypted.pem`).
5. Click Save.

### Step 5: Keep it Awake 24/7
Render puts free web services to sleep after 15 minutes of inactivity. To prevent this:
1. Create a free account at [UptimeRobot](https://uptimerobot.com).
2. Create a new **HTTP(s) Monitor**.
3. Set the URL to your Render Web Service URL (e.g., `https://oracle-sniper.onrender.com`).
4. Set the Interval to **14 Minutes**.

The bot will now run forever. You can visit your Render URL at any time to watch the live terminal dashboard!

---

## 📜 License & Legal
- **License**: MIT License - Free to use, modify, and distribute.
- **Legal Disclaimer**: This software is for **Educational Purposes Only**. By using this software, you agree to the terms in the [DISCLAIMER.md](DISCLAIMER.md). The creator assumes no liability for Oracle account suspensions or any legal actions.

---

### Keywords for Search Engines
`oracle cloud free tier`, `out of host capacity`, `always free instance`, `oracle a1 flex sniper`, `oci-cli alternative`, `oracle cloud bot`, `oracle arm server`, `ap-mumbai-1 full`, `oracle vps script`, `github actions banned oracle`

# Connect the agent to a real WhatsApp number (free Meta test number)

Time: about 15 minutes. Cost: free. You need a Facebook account and your own WhatsApp phone.
Meta's own guide: https://developers.facebook.com/documentation/business-messaging/whatsapp/get-started

The agent already runs in n8n. These steps only connect a WhatsApp number to it.

## 1. Make a Meta app (5 min)
1. Open https://developers.facebook.com/apps and sign in with Facebook. If it asks, register as a developer (verify with your phone).
2. Click **Create App**. Name it e.g. `Brew Bean Demo`.
3. Use case: choose **Connect with customers through WhatsApp**. Pick or create a business portfolio. Click **Create app**.

## 2. Get the test number and send yourself a message (3 min)
1. In the app, open **WhatsApp > API Setup** (Quickstart > Start using the API).
2. Click **Generate access token**. Copy it somewhere safe. It works for about a day; when it stops, generate a new one.
3. Copy two numbers shown on the page: **Phone number ID** and **WhatsApp Business Account ID**.
4. Under **To**, add your own WhatsApp number (Meta sends a code to verify it).
5. Click **Send message**. You get a "hello world" message on WhatsApp. Reply "hi" to it (this opens the 24-hour chat window).

## 3. Put the token in n8n (2 min) — only you do this, never share the token
1. n8n > **Credentials** > open **WhatsApp - Brew & Bean demo (paste your token)**.
2. Access Token: paste the token. Business Account ID: paste the WhatsApp Business Account ID. Save.
3. Open the workflow **Brew & Bean - WhatsApp link (Meta Cloud API)** > node **Settings** > replace `PASTE_YOUR_PHONE_NUMBER_ID` with the Phone number ID. Save and Publish.

## 4. Tell Meta where to send messages (3 min)
1. Make sure the live-demo tunnel is running. With your own domain on Cloudflare (our setup): `docker compose -f docker-compose.yml -f docker-compose.fixed.yml up -d` in `live-demo`, link `https://demo.askmih.com`. Without a domain: `docker compose up -d` and copy the `https://....trycloudflare.com` link from `docker compose logs cloudflared` (it changes on every restart).
2. In the Meta app: **WhatsApp > Configuration > Webhook > Edit**.
   - Callback URL: `https://demo.askmih.com/whatsapp` (or `https://YOUR-TUNNEL.trycloudflare.com/whatsapp`)
   - Verify token: `brewbean-demo-verify`
   - Click **Verify and save**. (n8n answers Meta's check automatically.)
3. Under **Webhook fields**, click **Subscribe** next to **messages**.

## 5. Switch the app to Live (needed for real messages)
While the Meta app is in **Development** mode, Meta only sends the dashboard's test events, not real WhatsApp messages.
1. **App settings > Basic** > Privacy Policy URL: `https://github.com/MdimtiazHossain/brewbean-whatsapp-order-agent/blob/main/docs/privacy.md` > Save.
2. At the top, switch **App Mode** from Development to **Live**. (No App Review is needed for this.)

## 6. Test
Send to the test number from your WhatsApp: `2 bags of Colombia ground for drip. Sarah Miller, 120 Main St, Edison, NJ 08817`
You get the order summary. Reply `yes` and you get the order number, a demo payment link and the expected delivery dates. The order appears in the n8n data table `bbw_orders`, and the owner gets a Telegram alert.

## If something doesn't work
- **Verify and save fails:** tunnel not running, or the link changed (a quick tunnel gets a new link on every restart; update the Callback URL).
- **No reply and no new execution in n8n:** the app is still in Development mode (step 5). In Configuration > Webhook fields, the **Test** button next to `messages` should create an execution in n8n; if it does, the link works.
- **Still no new execution after Live:** the app may not be subscribed to your WhatsApp Business Account. In Graph API Explorer (or an n8n HTTP Request node with the WhatsApp credential) send `POST https://graph.facebook.com/v23.0/YOUR_WABA_ID/subscribed_apps`. It should answer `{"success": true}`. This was the fix in our own setup.
- **No reply on WhatsApp:** token expired (generate a new one and paste it in the n8n credential), or your number isn't in the **To** list.
- **Reply only after 24 hours of silence fails:** WhatsApp lets a business send free text only within 24 hours of the customer's last message. That is a WhatsApp rule.

## Before a real shop uses it
- A real business phone number and a permanent token (System User in Meta Business Settings) instead of the test number and 24-hour token.
- A server that is always on (the tunnel here runs from a PC).
- Check Meta's `X-Hub-Signature-256` header with the app secret so only Meta can call the webhook.

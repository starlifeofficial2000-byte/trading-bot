# GBP/USD Signals phone app (Flutter, Android)

The app logs in to your website (`http://62.238.62.136:8000`), shows the live price, the current
signal (entry, stop loss, take profit, lot size) and the book checklist, and gives you a phone
notification for every 👀 heads-up and 🚨 signal, even when the app is closed.
It works together with Telegram: if both are set up, you get both.

Notifications go through Firebase Cloud Messaging (free, by Google).
You do steps 1 to 4 once.

## 1. Make a Firebase project (in your browser, 5 minutes)
1. Go to <https://console.firebase.google.com> and sign in with your Google account.
2. Click **Create a project**, name it `signals`, click through (Google Analytics can be off).
3. On the project page click the **Android** icon ("Add app").
4. Android package name: `com.danieltrading.signals_app` (exactly this). Click **Register app**.
5. Click **Download google-services.json**. Skip the remaining steps (they are already done in this code).

## 2. Put google-services.json in the app
Copy the file you downloaded to `mobile_app/android/app/google-services.json` on your PC
(next to `build.gradle.kts`).

## 3. Give the server its Firebase key
1. In the Firebase console click the ⚙️ gear → **Project settings** → **Service accounts** tab.
2. Click **Generate new private key** → **Generate key**. A `.json` file downloads.
3. Rename it to `firebase-key.json`.
4. With WinSCP, upload it into the `trading-bot` folder on your VPS (the same folder as `.env` and `docker-compose.yml`).
5. In PowerShell (SSH to the VPS), update and restart:
   ```bash
   cd trading-bot
   git pull
   docker compose up -d --build
   ```
Keep this file private: it lets anyone send notifications from your Firebase project. It is in `.gitignore`, so it is never uploaded to GitHub.

## Try it in Chrome first (optional)
Your VPS needs the latest version for this (`git pull` + `docker compose up -d --build`), because it
has to allow Chrome on your PC to talk to it. Then on your PC:
```powershell
cd trading-bot\mobile_app
flutter pub get
flutter run -d chrome
```
Chrome opens with the app. Log in and check the screens and the chart. In Chrome there are no
notifications, and the chart reloads every 30 seconds instead of moving with every tick.
Both work in the Android app. Press `q` in PowerShell to stop.

## 4. Build the app on your PC
1. Install Flutter: <https://docs.flutter.dev/get-started/install/windows/mobile> (it also asks you to install Android Studio, which brings the Android SDK).
2. Check it: open PowerShell and run `flutter doctor`. Fix anything with a red ✗ in the Android lines.
3. Get the code: `git clone https://github.com/starlifeofficial2000-byte/trading-bot.git`
   (or `git pull` inside it if you already have it), then:
   ```powershell
   cd trading-bot\mobile_app
   flutter pub get
   flutter build apk --release
   ```
4. The app is at `mobile_app\build\app\outputs\flutter-apk\app-release.apk`.
   Send it to your phone (USB cable, Google Drive, or WhatsApp to yourself), tap it and allow
   "install unknown apps" when Android asks.
   Or, with the phone plugged in by USB and USB debugging on, just run `flutter run --release`.

## 5. Use it
1. Open **GBP/USD Signals**, check the website address, type your `DASHBOARD_USER` and `DASHBOARD_PASSWORD`, tap **Log in**.
2. Tap **Allow** when it asks for notifications.
3. Tap the ⋮ menu → **Send test notification**. You should get "✅ Test from your GBP/USD assistant".

The **Chart** card shows the last 24 hours of 15m candles (tap 4H or 1D to switch). A blue dashed line
marks the live price. When there is a trade, white/red/green lines mark entry, stop loss and take profit.
Every signal is a solid arrow on the candle where it came (green up = buy, red down = sell), and every
heads-up an orange outline arrow.

You stay logged in for 30 days. The screen updates every 30 seconds, or pull down to refresh.

## If something goes wrong
First tap ⋮ → **Why no notifications?** It checks each step (phone permission, phone registered,
key on the server, last send) and shows a red mark on the one that is broken.

- **"Phone saved, but the server has no firebase-key.json yet"**: step 3 is missing, or the file
  has another name, or you didn't run `docker compose up -d --build` after uploading it.
- **"Cannot reach the website"**: check the address starts with `http://` and ends with `:8000`,
  and that the website opens in the phone's Chrome.
- **Build error about `google-services.json` missing**: step 2.
- **Test works but no signal alerts**: alerts only come when the market gives one. Heads-ups come at
  most once every 4 hours per direction. See the server log with `docker compose logs --tail 50 signals`.
- **No notifications at all**: Android Settings → Apps → GBP/USD Signals → Notifications → on.
  Some phones (Tecno, Infinix, Xiaomi, Samsung) also need Battery → **No restrictions** for the app.

## Update the app after a new version
1. VPS: `cd trading-bot`, `git pull`, `docker compose up -d --build`
2. PC: in `trading-bot` run `git pull`, then in `mobile_app` run `flutter build apk --release` and install the new APK over the old one (you stay logged in).

## What changed on the server
- `POST /api/login` gives the app a login token (same password as the website).
- `POST /api/devices` saves the phone's Firebase token in `data/devices.json` (kept across restarts).
- `GET /api/chart?tf=15min|4h|1day` gives the app recent candles (from memory, no extra Twelve Data calls), the trade plan and past alerts (`data/alerts.json`).
- `GET /api/push-status` feeds the "Why no notifications?" screen.
- When an alert fires, `app/notify.py` sends it to Telegram and to every saved phone (`app/push.py`).

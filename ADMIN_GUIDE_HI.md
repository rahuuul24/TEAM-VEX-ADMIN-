# TEAM VEX PANEL STORE — Admin Guide (Hindi)

## पहली बार Hosting Setup
1. Project को private GitHub repository में upload करें। `.env`, database file, backups या API secrets GitHub पर upload न करें।
2. Hosting service में Python Web Service बनाएं। Build command: `pip install -r requirements.txt`.
3. Start command: `flask --app app init-db && gunicorn app:app`.
4. Environment Variables में `SECRET_KEY`, `ADMIN_USERNAME`, `ADMIN_PASSWORD`, `DATABASE_URL`, `STORE_NAME`, `SUPPLIER_API_URL`, `SUPPLIER_API_KEY`, `SUPPLIER_MASTER_KEY` सेट करें।
5. `ADMIN_PASSWORD` कम से कम 12 characters का unique password रखें। `DATABASE_URL` persistent PostgreSQL database का होना चाहिए।
6. पुराने Telegram bot source में secrets exposed हैं। BotFather से पुराना bot token revoke करें और Supplier से API Key तथा Master Key rotate कराएं। नई keys केवल Hosting Environment Variables में डालें।

## Product Add करना
1. अपने Admin account से Login करें।
2. Admin → Add Product खोलें।
3. Product Name, Category (Root / Non-Root / iOS / PC / Other), Platform, Description, Normal Price, optional Pro Reseller Price और Duration भरें।
4. Delivery method चुनें:
   - **Manual stock keys:** Save के बाद Stock Manager में हर key अलग लाइन में paste करें।
   - **Supplier API automatic delivery:** Supplier का exact Product ID/PID डालें। API credentials hosting environment में configured होने चाहिए।
5. Save करें। Product Store पर दिखाई देगा। Admin में Hide करके उसकी बिक्री रोक सकते हैं।

## Supplier API कैसे काम करता है
- Website आपके पुराने Telegram bot source में मिले reseller API request method का उपयोग करती है।
- POST form fields: `api_key`, `action=buy`, `product_id`, `duration`, `quantity`.
- Header: `x-master-key`.
- Optional field: `android_id` (पुराने bot के function में optional था; इस Website form में customer device ID input अभी नहीं जोड़ा गया है)।
- Supplier से key मिलने पर ही customer wallet deduct किया जाता है।
- API timeout आने पर तुरंत Buy दोबारा न दबाएं; पुराना request supplier side पर पूरा हुआ या नहीं, पहले supplier से confirm करें। पुराने API request format में idempotency/order reference नहीं मिला।

## Deposit और Orders
1. Customer Deposit page पर QR scan करके भुगतान करता है और UPI transaction reference submit करता है।
2. यह build UPI payment को अपने-आप verify नहीं करता। Account owner/authorized adult अपने UPI app में payment देखकर ही Admin Dashboard से Approve करे।
3. Approve होने पर wallet credit होगा। Reject करने पर credit नहीं होगा।
4. Customer My Account में order history और delivered key देख सकता है।

## Pro Reseller
- Admin Dashboard से user का tier Normal या Pro सेट कर सकते हैं।
- Product बनाते समय optional Pro Reseller Price भर सकते हैं। Pro user को वह price दिखेगा।
- Pro membership fee की automatic payment/upgrade workflow इस build में शामिल नहीं है; tier Admin manually assign करता है।

## Data और Safety
- Production में persistent PostgreSQL इस्तेमाल करें; free host की local SQLite file मिट सकती है।
- Database backup नियमित लें।
- API keys, passwords, OTP, UPI PIN या bank credentials किसी को न भेजें।
- Supplier API order timeout के बाद duplicate order का जोखिम हो सकता है।

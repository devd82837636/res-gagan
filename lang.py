"""Every user-facing text in Hinglish (hi) and English (en)."""
import db

VERSION = "2026-12-15"
cache = {}

async def get(uid):
    if uid not in cache:
        cache[uid] = (await db.get_user(uid)).get("lang", "hi")
    return cache[uid]

async def set_lang(uid, code):
    cache[uid] = code if code in ("hi", "en") else "hi"
    await db.set_fields(uid, lang=cache[uid])

async def tx(uid, key, **kw):
    pair = T.get(key)
    if not pair:
        return key
    text = pair[1] if await get(uid) == "en" else pair[0]
    return text.format(**kw) if kw else text

# key: (hinglish, english)
T = {
    # --- generic ---
    "saved": ("Save ho gaya.", "Saved."),
    "need_text": ("Text bhejo.", "Please send some text."),
    "need_photo": ("Photo bhejo.", "Please send a photo."),
    "bad_id": ("Galat ID.", "Invalid ID."),
    "bad_format": ("Format: {fmt}", "Format: {fmt}"),
    "stop_hint": ("\n/stop se rok sakte ho.", "\nSend /stop to cancel."),
    "stopped": ("Rok diya.", "Stopped."),
    "nothing_running": ("Kuch chal nahi raha.", "Nothing is running."),
    "usage": ("Sahi link bhejo, jaise:\nPublic: https://t.me/ChannelName/101\nPrivate: https://t.me/c/123456/101 (pehle /login)\nRange: https://t.me/ChannelName/101-110",
              "Please send a valid link, for example:\nPublic: https://t.me/ChannelName/101\nPrivate: https://t.me/c/123456/101 (use /login first)\nRange: https://t.me/ChannelName/101-110"),
    "join_first": ("Bot use karne ke liye pehle channel join karo, phir dobara bhejo.", "Please join the channel(s) below first, then send again."),
    "banned": ("Aap is bot se block ho.", "You are blocked from this bot."),
    "banned_short": ("Abhi bot available nahi hai.", "The bot is not available right now."),
    "maintenance": ("🛠 Bot abhi maintenance me hai. Thodi der baad try karo.", "🛠 The bot is under maintenance. Please try again soon."),
    "wait_minute": ("1 minute baad dobara bhejo.", "Please wait a minute before sending again."),
    "support_sent": ("Message admin ko bhej diya.", "Your message was sent to the admin."),
    "coupon_bad": ("Code galat hai, khatam ho gaya ya aap use kar chuke ho.", "Invalid code, it is used up, or you already used it."),
    "choose_lang": ("Bhasha chuno / Choose language:", "Bhasha chuno / Choose language:"),
    "lang_set": ("Bhasha Hindi set ho gayi.", "Language set to English."),
    "unlimited": ("Unlimited", "Unlimited"),
    "left": ("bacha", "left"),
    "ref_link": ("Referral link:", "Referral link:"),
    "btn_share": ("Share karo, 1 din premium pao", "Share and earn 1 day premium"),
    "btn_premium": ("💎 Premium", "💎 Premium"),
    "btn_renew": ("💎 Premium lo", "💎 Get Premium"),
    "btn_transfer": ("🔁 Premium Transfer", "🔁 Transfer Premium"),
    "btn_contact": ("Admin se baat karo", "Contact Admin"),
    "premium_only": ("Ye feature sirf premium ke liye hai.", "This feature is for premium users only."),
    "terms": ("Terms:\n1. Sirf wahi content save karo jiska aapko haq ya permission hai.\n2. Copyright content share karna mana hai; zimmedari user ki hai.\n3. Galat use par access band ho sakta hai.\n4. Uptime ki guarantee nahi hai.",
              "Terms:\n1. Save only content you have the right or permission to use.\n2. Sharing copyrighted content is not allowed; the user is responsible.\n3. Misuse can lead to a ban.\n4. There is no uptime guarantee."),
    "faq": ("❓ Aksar puche jaane wale sawal\n\n• Public channel: bas link bhejo.\n• Private channel: pehle /login, aap us channel me joined hone chahiye.\n• Range: https://t.me/ChannelName/101-120\n• Free limit: roz {fdaily} posts, ek batch me {fbatch}. Premium: unlimited, batch {batch}.\n• Batch beech me ruk jaye to /retry se failed posts dobara chalao.\n• Premium: /premium. Madad: /support likhkar message.",
            "❓ FAQ\n\n• Public channel: just send the link.\n• Private channel: use /login first, and you must have joined that channel.\n• Range: https://t.me/ChannelName/101-120\n• Free limit: {fdaily} posts a day, {fbatch} per batch. Premium: unlimited, batch of {batch}.\n• If some posts fail, run /retry to try only those again.\n• Premium: /premium. Help: /support your message."),
    "pong": ("🏓 Pong! {ms} ms\nUptime: {up}\nChalte batch: {active}\nQueue me: {queue}", "🏓 Pong! {ms} ms\nUptime: {up}\nRunning batches: {active}\nIn queue: {queue}"),
    "top_head": ("🏆 Top Referrers", "🏆 Top Referrers"),
    "history_head": ("🕘 Aapki pichli saves (naye pehle)", "🕘 Your recent saves (newest first)"),
    "history_none": ("Abhi tak kuch save nahi hua.", "Nothing saved yet."),
    # --- batch ---
    "starting": ("Shuru ho raha hai...", "Starting..."),
    "resumed": ("▶️ Bot restart hua tha, aapka batch wahin se dobara shuru ho gaya.", "▶️ The bot restarted. Your batch has resumed where it stopped."),
    "queue": ("⏳ Queue number: {n}\nPremium users ko pehle mauka milta hai.", "⏳ Queue number: {n}\nPremium users are served first."),
    "t_running": ("Batch chal raha hai", "Batch running"),
    "t_done": ("Completed", "Completed"),
    "t_stopped": ("Stopped", "Stopped"),
    "t_quota": ("Stopped (aaj ka free quota khatam, /premium dekho)", "Stopped (today's free quota is over, see /premium)"),
    "batch_running": ("Ek batch pehle se chal raha hai. /stop karo.", "A batch is already running. Use /stop first."),
    "cap": ("Aapke plan ki batch limit {limit} hai, {first}-{last} tak save karunga.", "Your plan's batch limit is {limit}, so I will save {first}-{last}."),
    "need_login": ("Is link ke liye pehle /login karo.", "Please /login first for this link."),
    "target_not_admin": ("Target chat ke aap admin nahi ho. /remove_chat ya /set_chat karo.", "You are not an admin of the target chat. Use /remove_chat or /set_chat."),
    "custom_bot_fail": ("Custom bot start nahi hua, main bot se bhej raha hoon: {e}", "Your custom bot could not start, using the main bot: {e}"),
    "custom_hint": (" (apne custom bot me /start bhejo)", " (send /start to your custom bot)"),
    "not_found": ("Message nahi mila.", "Message not found."),
    "try_login": (" /login try karo.", " Try /login."),
    "post_fail": ("Fail: {e}", "Failed: {e}"),
    "failed_ids": ("Failed IDs: {ids}\nSirf inhe dobara chalane ke liye: /retry", "Failed IDs: {ids}\nRun only these again with /retry"),
    "no_failed": ("Koi failed post nahi hai.", "There are no failed posts."),
    # --- login ---
    "login_ask": ("Phone number bhejo (+91...). /stop se rok sakte ho.", "Send your phone number (+91...). Send /stop to cancel."),
    "login_phone_fmt": ("Number country code ke saath bhejo, jaise +91...", "Send the number with country code, like +91..."),
    "login_otp": ("OTP space ke saath bhejo, jaise: 1 2 3 4 5", "Send the OTP with spaces, like: 1 2 3 4 5"),
    "login_2fa": ("2-step password bhejo.", "Send your 2-step password."),
    "login_bad_pw": ("Galat password, dobara bhejo ya /stop.", "Wrong password, send again or /stop."),
    "login_done": ("Login ho gaya. Ab private link bhejo.", "Logged in. You can send private links now."),
    "login_fail": ("Login fail: {e}\n/login se dobara try karo.", "Login failed: {e}\nTry /login again."),
    "session_ask": ("Pyrogram V2 session string bhejo. Ye aapke account ka poora access deta hai, sirf apna hi daalo.", "Send your Pyrogram V2 session string. It gives full access to your account, so only send your own."),
    "session_ok": ("Session add ho gaya.", "Session added."),
    "session_bad": ("Session kaam nahi kiya: {e}", "The session did not work: {e}"),
    "logout_ok": ("Logout ho gaya.", "Logged out."),
    "logout_partial": ("Session DB se hata diya, par Telegram error: {e}", "Session removed from the database, but Telegram returned an error: {e}"),
    "bot_set": ("@{u} set ho gaya. Us bot me /start zaroor bhejo.", "@{u} is set. Send /start to that bot once."),
    "bot_bad": ("Token kaam nahi kiya: {e}", "The token did not work: {e}"),
    "bot_removed": ("Custom bot hata diya.", "Custom bot removed."),
    # --- settings ---
    "p_set_chat": ("Chat ID bhejo (-100...). Topic ke liye -100.../TOPIC_ID. Bot aur aap dono wahan admin hone chahiye. Premium me 3 tak chat ban sakti hain.",
                   "Send the chat ID (-100...). For a topic use -100.../TOPIC_ID. You and the bot must be admins there. Premium can add up to 3 chats."),
    "p_rename": ("File name me lagane wala tag bhejo.", "Send the tag to add to file names."),
    "p_set_footer": ("Footer text bhejo.", "Send the footer text."),
    "p_set_replace": ("Aise bhejo: OLD | NEW", "Send it like: OLD | NEW"),
    "p_set_delete": ("Caption se hatane wala text bhejo.", "Send the text to delete from captions."),
    "p_setthumb": ("Thumbnail wali photo bhejo.", "Send the thumbnail photo."),
    "c_remove_chat": ("Ab files private chat me aayengi.", "Files will now come to your private chat."),
    "c_remove_footer": ("Footer hata diya.", "Footer removed."),
    "c_rmthumb": ("Thumbnail hata diya.", "Thumbnail removed."),
    "reset_done": ("Sab settings reset ho gayi.", "All settings were reset."),
    "above_on": ("Caption ab media ke upar aayega.", "Caption will now appear above the media."),
    "above_off": ("Caption ab media ke neeche aayega.", "Caption will now appear below the media."),
    "rules_head": ("Current rules:\n{rules}\n\nHatane ke liye: /{cmd} TEXT", "Current rules:\n{rules}\n\nTo remove one: /{cmd} TEXT"),
    "rule_missing": ("Ye rule nahi mila.", "That rule was not found."),
    "rule_removed": ("Rule hata diya.", "Rule removed."),
    "thumb_saved": ("Thumbnail save ho gaya.", "Thumbnail saved."),
    "thumb_fail": ("Thumbnail nahi ban paya.", "Could not make the thumbnail."),
    "not_admin": ("Aap us chat ke admin nahi ho.", "You are not an admin of that chat."),
    "chat_fail": ("Chat access fail (bot ko admin banao): {e}", "Could not access the chat (make the bot an admin): {e}"),
    "chat_max": ("Maximum {n} chat hi ho sakti hain. Pehle /remove_chat karo.", "You can add at most {n} chats. Use /remove_chat first."),
    "chat_saved": ("Save ho gaya. Ab {n} target chat hai.", "Saved. You now have {n} target chat(s)."),
    "autodel_off": ("Auto-delete band.", "Auto-delete is off."),
    "autodel_set": ("Ab aapko bheji files {n} minute baad delete ho jayengi.", "Files sent to you will now be deleted after {n} minutes."),
    "autodel_usage": ("Use: /autodelete MINUTES (1-10080) ya /autodelete off\nAbhi: {now}", "Use: /autodelete MINUTES (1-10080) or /autodelete off\nNow: {now}"),
    # --- premium ---
    "plans_head": ("💎 **Premium Plans**", "💎 **Premium Plans**"),
    "offer_banner": ("🔥 **{pct}% OFF** limited time offer!", "🔥 **{pct}% OFF** for a limited time!"),
    "plans_perks": ("✅ Unlimited daily posts\n✅ {batch} posts tak ek batch\n✅ Queue me sabse pehle\n✅ Apna custom bot, 3 target chat, auto-delete\n✅ Bina branding\n\nFree: roz {fdaily} posts, batch {fbatch}.\n\nPlan chuno:",
                    "✅ Unlimited daily posts\n✅ Batches up to {batch} posts\n✅ First in the queue\n✅ Own custom bot, 3 target chats, auto-delete\n✅ No branding\n\nFree: {fdaily} posts a day, batch of {fbatch}.\n\nChoose a plan:"),
    "pay_method": ("**{label} Premium**\nPayment method chuno:", "**{label} Premium**\nChoose a payment method:"),
    "btn_upi": ("Pay ₹{inr} via UPI (cheaper)", "Pay ₹{inr} via UPI (cheaper)"),
    "btn_star": ("Pay via ⭐ {stars} (instant)", "Pay via ⭐ {stars} (instant)"),
    "upi_caption": ("**Pay ₹{inr} for {label}**\n\nUPI ID: `{upi}`\n\n1. Scan QR or pay to the UPI ID\n2. Send the payment screenshot here\n   (put the 12-digit UTR in the caption if you can)\n\nSend /cancel to stop.",
                    "**Pay ₹{inr} for {label}**\n\nUPI ID: `{upi}`\n\n1. Scan QR or pay to the UPI ID\n2. Send the payment screenshot here\n   (put the 12-digit UTR in the caption if you can)\n\nSend /cancel to stop."),
    "stars_off": ("Stars payment abhi available nahi.", "Stars payment is not available right now."),
    "need_shot": ("Payment ka screenshot (photo) bhejo, ya /stop.", "Please send the payment screenshot (photo), or /stop."),
    "shot_dup": ("Ye screenshot/UTR pehle hi submit ho chuka hai.", "This screenshot/UTR was already submitted."),
    "shot_sent": ("Screenshot admin ko bhej diya. Verify hote hi premium active hoga.", "Screenshot sent to the admin. Premium activates as soon as it is verified."),
    "upi_rejected": ("❌ Payment verify nahi hua. Admin se baat karo.", "❌ Your payment could not be verified. Please contact the admin."),
    "premium_active": ("✅ Premium active. Valid till {until}", "✅ Premium is active. Valid till {until}"),
    "transfer_ask": ("Jis user ko premium dena hai uski ID bhejo (wo /profile se dekh sakta hai).\nAapka poora bacha premium chala jayega.\n/stop se rok sakte ho.",
                     "Send the ID of the user who should get your premium (they can see it in /profile).\nYour whole remaining premium will move to them.\nSend /stop to cancel."),
    "transfer_bad": ("Sahi user ID bhejo. /premium se dobara try karo.", "Send a valid user ID. Try again from /premium."),
    "transfer_nostart": ("Is user ne bot start nahi kiya hai.", "This user has not started the bot."),
    "transfer_fail": ("Transfer nahi hua: aapke paas premium nahi, ya us user ke paas pehle se hai.", "Transfer failed: you have no premium, or that user already has it."),
    "transfer_ok": ("Premium transfer ho gaya.", "Premium transferred."),
    "transfer_got": ("🎁 Aapko premium mila hai. Valid till {until}", "🎁 You received premium. Valid till {until}"),
    "expiring": ("⏰ Aapka premium {until} ko khatam ho raha hai. Renew karke batch aur queue ke faayde banaye rakho.", "⏰ Your premium ends on {until}. Renew to keep the batch and queue benefits."),
    "expired": ("Aapka premium khatam ho gaya. Wapas lene ke liye neeche dabao.", "Your premium has ended. Tap below to get it back."),
    "ref_new": ("🎉 Naya referral! 1 din premium mila. Valid till {until}\nTotal referrals: {count}", "🎉 New referral! You got 1 day of premium. Valid till {until}\nTotal referrals: {count}"),
    "ref_bonus": ("\n🎁 Milestone bonus: +{days} din premium!", "\n🎁 Milestone bonus: +{days} days of premium!"),
}

HELP = {
    "hi": [
        "**📥 Saving (1/4)**\n\n**Single post:** link bhejo\n`https://t.me/ChannelName/101`\n\n**Range:** kai posts ek saath\n`https://t.me/ChannelName/101-120`\n\n**Private channel:** pehle /login, aap channel me joined ho\n`https://t.me/c/123456/101`\n\n**/stop** - batch ya chalu step roko\nExample: `/stop`\n\n**/retry** - sirf failed posts dobara\nExample: `/retry`\n\n**/login** - phone aur OTP se login\nExample: `/login`, phir `+919876543210`\n\n**/session** - apni session string add karo\nExample: `/session`, phir string paste karo\n\n**/logout** - login hata do\nExample: `/logout`",
        "**✏️ Caption (2/4)**\n\n**/caption_above** - caption upar/neeche\nExample: `/caption_above`\n\n**/set_replace** - shabd badlo\nExample: `/set_replace @oldchannel | @mychannel`\n\n**/remove_replace** - rule hatao\nExample: `/remove_replace @oldchannel`\n\n**/set_delete** - caption se text hatao\nExample: `/set_delete Join Now`\n\n**/remove_delete** - rule hatao\nExample: `/remove_delete Join Now`\n\n**/set_footer** - har caption ke end me text\nExample: `/set_footer Shared by @mychannel`\n\n**/remove_footer** - footer hatao\nExample: `/remove_footer`",
        "**📁 Files (3/4)**\n\n**/set_chat** - files group/channel me bhejo (aap aur bot admin hon)\nExample: `/set_chat -1001234567890`\n\n**/remove_chat** - wapas private chat me\nExample: `/remove_chat`\n\n**/rename** - file name me tag\nExample: `/rename @mychannel`\n\n**/setthumb** - apna thumbnail\nExample: `/setthumb`, phir photo bhejo\n\n**/rmthumb** - thumbnail hatao\nExample: `/rmthumb`\n\n**/reset** - sab settings saaf\nExample: `/reset`\n\n**/autodelete** - files kuch der baad delete (premium)\nExample: `/autodelete 30` ya `/autodelete off`\n\n**/setbot** - apne bot se files pao (premium)\nExample: `/setbot 123456:ABC-token`\n\n**/rembot** - apna bot hatao\nExample: `/rembot`",
        "**👤 Account (4/4)**\n\n**/profile** - ID, plan, referrals, aaj ki limit\nExample: `/profile`\n\n**/premium** - plans, payment, transfer\nExample: `/premium`, phir `30 Days`\n\n**/history** - pichli saves\nExample: `/history`\n\n**/top** - referral leaderboard\nExample: `/top`\n\n**/redeem** - coupon se premium\nExample: `/redeem ABC123`\n\n**/support** - admin ko message\nExample: `/support payment ke baad premium nahi mila`\n\n**/language** - Hindi ya English\nExample: `/language`\n\n**/faq**, **/ping**, **/whatsnew**, **/terms**, **/start**, **/help**\n\n**Referral:** /profile me apna link lo. Har naye user par 1 din premium free; 5 referral par +7 din, 10 par +30 din.",
    ],
    "en": [
        "**📥 Saving (1/4)**\n\n**Single post:** send the link\n`https://t.me/ChannelName/101`\n\n**Range:** many posts at once\n`https://t.me/ChannelName/101-120`\n\n**Private channel:** /login first, and you must be a member\n`https://t.me/c/123456/101`\n\n**/stop** - stop a batch or the current step\nExample: `/stop`\n\n**/retry** - run only the failed posts again\nExample: `/retry`\n\n**/login** - log in with phone and OTP\nExample: `/login`, then `+919876543210`\n\n**/session** - add your own session string\nExample: `/session`, then paste the string\n\n**/logout** - remove your login\nExample: `/logout`",
        "**✏️ Caption (2/4)**\n\n**/caption_above** - caption above or below\nExample: `/caption_above`\n\n**/set_replace** - replace words\nExample: `/set_replace @oldchannel | @mychannel`\n\n**/remove_replace** - remove a rule\nExample: `/remove_replace @oldchannel`\n\n**/set_delete** - delete text from captions\nExample: `/set_delete Join Now`\n\n**/remove_delete** - remove a rule\nExample: `/remove_delete Join Now`\n\n**/set_footer** - text at the end of every caption\nExample: `/set_footer Shared by @mychannel`\n\n**/remove_footer** - remove the footer\nExample: `/remove_footer`",
        "**📁 Files (3/4)**\n\n**/set_chat** - send files to a group/channel (you and the bot must be admins)\nExample: `/set_chat -1001234567890`\n\n**/remove_chat** - back to your private chat\nExample: `/remove_chat`\n\n**/rename** - tag in file names\nExample: `/rename @mychannel`\n\n**/setthumb** - your own thumbnail\nExample: `/setthumb`, then send a photo\n\n**/rmthumb** - remove the thumbnail\nExample: `/rmthumb`\n\n**/reset** - clear all settings\nExample: `/reset`\n\n**/autodelete** - delete files after a while (premium)\nExample: `/autodelete 30` or `/autodelete off`\n\n**/setbot** - receive files through your own bot (premium)\nExample: `/setbot 123456:ABC-token`\n\n**/rembot** - remove your bot\nExample: `/rembot`",
        "**👤 Account (4/4)**\n\n**/profile** - ID, plan, referrals, today's limit\nExample: `/profile`\n\n**/premium** - plans, payment, transfer\nExample: `/premium`, then `30 Days`\n\n**/history** - your recent saves\nExample: `/history`\n\n**/top** - referral leaderboard\nExample: `/top`\n\n**/redeem** - premium from a coupon\nExample: `/redeem ABC123`\n\n**/support** - message the admin\nExample: `/support I paid but got no premium`\n\n**/language** - Hindi or English\nExample: `/language`\n\n**/faq**, **/ping**, **/whatsnew**, **/terms**, **/start**, **/help**\n\n**Referral:** get your link in /profile. 1 free day for every new user; +7 days at 5 referrals, +30 days at 10.",
    ],
}

WHATSNEW = {
    "hi": "🆕 Naya update (15 Dec 2026)\n\n🔁 Reliability\n• Bot restart ho to batch wahin se dobara chalu\n• Queue number dikhta hai, premium ko pehle mauka\n• /retry se sirf failed posts dobara\n• Progress message par ❌ Stop button\n• Batch ke end me files, size aur time ki summary\n\n💎 Premium\n• Queue me priority, 3 target chat, /autodelete\n• Free quota khatam ho to seedha Premium button\n• Premium khatam hone se 2 din pehle reminder\n• Kabhi kabhi festival discount offers\n• Referral milestone: 5 par +7 din, 10 par +30 din\n\n✨ Naya\n• /history, /top, /faq, /ping\n• /language se Hindi ya English",
    "en": "🆕 New update (15 Dec 2026)\n\n🔁 Reliability\n• Batches resume where they stopped after a bot restart\n• Queue number shown, premium goes first\n• /retry runs only the failed posts again\n• ❌ Stop button on the progress message\n• Summary of files, size and time after every batch\n\n💎 Premium\n• Queue priority, 3 target chats, /autodelete\n• A Premium button appears when the free quota ends\n• Reminder 2 days before premium expires\n• Occasional festival discount offers\n• Referral milestones: +7 days at 5, +30 days at 10\n\n✨ New\n• /history, /top, /faq, /ping\n• /language for Hindi or English",
}

async def help_pages(uid):
    return HELP["en" if await get(uid) == "en" else "hi"]

async def whatsnew(uid):
    code = "en" if await get(uid) == "en" else "hi"
    return await db.get_setting(f"whatsnew_{code}", WHATSNEW[code])

async def ensure_whatsnew():
    """A new VERSION replaces the stored What's New text, so every release shows its own changes."""
    if await db.get_setting("whatsnew_version", "") != VERSION:
        for code in ("hi", "en"):
            await db.set_setting(f"whatsnew_{code}", WHATSNEW[code])
        await db.set_setting("whatsnew_version", VERSION)

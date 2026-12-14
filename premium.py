import io
import re
import time
from urllib.parse import quote

from pyrogram import filters

import db
import login
from config import ADMIN_CONTACT, FREE_DAILY_LIMIT, OWNER_ID, PLANS, PREMIUM_BATCH_LIMIT, UPI_ID
from core import Button, Markup, bot, private, states

def ist(ts):
    return time.strftime("%d-%b-%Y %I:%M %p IST", time.gmtime(ts + 19800))

def day(ts):
    return time.strftime("%d %b %Y", time.gmtime(ts + 19800))

def plan_text():
    lines = []
    for label, _d, stars, inr in PLANS.values():
        upi = f"₹{inr} UPI (cheaper)  |  " if UPI_ID else ""
        lines.append(f"• **{label}**: {upi}{stars} ⭐")
    return ("💎 **Premium Plans**\n\n" + "\n".join(lines) +
            f"\n\n✅ Unlimited daily posts\n✅ {PREMIUM_BATCH_LIMIT} posts tak ek batch\n"
            "✅ Apna custom bot\n\nPlan chuno:")

def plan_markup():
    rows = [[Button(v[0], callback_data=f"pay:plan:{k}") for k, v in PLANS.items()],
            [Button("🔁 Transfer Premium", callback_data="pay:transfer:x")]]
    if ADMIN_CONTACT:
        rows.append([Button("Contact Admin", url=ADMIN_CONTACT)])
    return Markup(rows)

async def notify_owners(text, photo=None, **kw):
    for owner in OWNER_ID:
        try:
            if photo:
                await bot.send_photo(owner, photo, caption=text, **kw)
            else:
                await bot.send_message(owner, text, **kw)
        except Exception as e:
            print(f"Owner notify failed: {e}")

async def grant(uid, days):
    until = await db.add_premium(uid, days)
    try:
        await bot.send_message(uid, f"✅ Premium active. Valid till {ist(until)}")
    except Exception:
        pass
    return until

@bot.on_message(filters.command("premium") & private)
async def premium_cmd(_, m):
    states.pop(m.from_user.id, None)
    await login.abort(m.from_user.id)
    await m.reply_text(plan_text(), reply_markup=plan_markup())

@bot.on_message(filters.command("terms") & private)
async def terms_cmd(_, m):
    await m.reply_text(
        "Terms:\n1. Sirf wahi content save karo jiska aapko haq ya permission hai.\n"
        "2. Copyright content share karna mana hai; zimmedari user ki hai.\n"
        "3. Galat use par access band ho sakta hai.\n4. Uptime ki guarantee nahi hai.")

def upi_qr(amount, label):
    import qrcode
    link = (f"upi://pay?pa={quote(UPI_ID, safe='@')}&pn=Premium&am={amount}"
            f"&cu=INR&tn={quote('Premium ' + label)}")
    image = io.BytesIO()
    qrcode.make(link).save(image, format="PNG")
    image.seek(0)
    image.name = "upi_qr.png"
    return image

@bot.on_callback_query(filters.regex(r"^pay:"))
async def pay_click(_, q):
    _x, action, key = q.data.split(":")
    uid = q.from_user.id
    if action == "transfer":
        await login.abort(uid)
        states[uid] = ("transfer", None)
        await q.message.reply_text(
            "Jis user ko premium dena hai uski ID bhejo (wo /profile se dekh sakta hai).\n"
            "Aapka poora bacha premium chala jayega.\nSend /cancel to stop.")
        return await q.answer()

    label, _days, stars, inr = PLANS[key]
    if action == "plan":
        rows = []
        if UPI_ID:
            rows.append([Button(f"Pay ₹{inr} via UPI (cheaper)", callback_data=f"pay:upi:{key}")])
        rows.append([Button(f"Pay via ⭐ {stars} (instant)", callback_data=f"pay:star:{key}")])
        await q.message.reply_text(f"**{label} Premium**\nPayment method chuno:",
                                   reply_markup=Markup(rows))
        return await q.answer()

    if action == "upi":
        await q.answer()
        await login.abort(uid)
        states[uid] = ("shot", key)
        caption = (f"**Pay ₹{inr} for {label}**\n\nUPI ID: `{UPI_ID}`\n\n"
                   "1. Scan QR or pay to the UPI ID\n"
                   "2. Send the payment screenshot here\n"
                   "   (put the 12-digit UTR in the caption if you can)\n\n"
                   "Send /cancel to stop.")
        try:
            await bot.send_photo(uid, upi_qr(inr, label), caption=caption)
        except Exception as e:
            print(f"QR failed: {e}")
            await q.message.reply_text(caption)
        return

    try:
        from pyrogram.types import LabeledPrice
        await bot.send_invoice(
            chat_id=uid, title=f"Premium {label}", description=f"{label} premium access",
            payload=f"{key}:{uid}", currency="XTR",
            prices=[LabeledPrice(label=label, amount=stars)])
        await q.answer()
    except Exception as e:
        print(f"Invoice failed: {e}")
        await q.answer("Stars payment abhi available nahi.", show_alert=True)

async def submit_screenshot(m, key):
    """Forward a UPI screenshot to the owners. Returns (finished, reply)."""
    if not m.photo:
        return False, "Payment ka screenshot (photo) bhejo, ya /cancel."
    uid = m.from_user.id
    label, days, _s, inr = PLANS[key]
    utr = re.search(r"(?<!\d)\d{12}(?!\d)", m.caption or "")
    ref = utr[0] if utr else "s" + m.photo.file_unique_id
    if not await db.new_payment(f"upi:{ref}", uid=uid, days=days, status="pending"):
        return True, "Ye screenshot/UTR pehle hi submit ho chuka hai."
    await notify_owners(
        f"💰 UPI payment request\nUser: `{uid}`\nPlan: {label} (₹{inr})\n"
        f"UTR: {utr[0] if utr else 'nahi diya'}\n\nBank/UPI app me paisa check karke hi approve karo.",
        photo=m.photo.file_id,
        reply_markup=Markup([[Button("✅ Approve", callback_data=f"upi:ok:{ref}"),
                              Button("❌ Reject", callback_data=f"upi:no:{ref}")]]))
    return True, "Screenshot admin ko bhej diya. Verify hote hi premium active hoga."

@bot.on_callback_query(filters.regex(r"^upi:"))
async def upi_review(_, q):
    if q.from_user.id not in OWNER_ID:
        return await q.answer("Sirf owner ke liye.", show_alert=True)
    _x, action, ref = q.data.split(":", 2)
    record = await db.close_payment(f"upi:{ref}", action == "ok")
    if not record:
        return await q.answer("Ye request pehle hi handle ho chuki hai.", show_alert=True)
    if action == "ok":
        await grant(record["uid"], record["days"])
    else:
        try:
            await bot.send_message(record["uid"], "❌ Payment verify nahi hua. Admin se baat karo.")
        except Exception:
            pass
    verdict = "APPROVED" if action == "ok" else "REJECTED"
    await q.message.edit_caption(f"{q.message.caption}\n\n{verdict}")
    await q.answer("Done")

async def transfer(uid, text):
    if not text.isdigit() or int(text) == uid:
        return "Sahi user ID bhejo. /premium se dobara try karo."
    target = int(text)
    if not (await db.get_user(target))["joined"]:
        return "Is user ne bot start nahi kiya hai."
    until = await db.transfer_premium(uid, target)
    if not until:
        return "Transfer nahi hua: aapke paas premium nahi, ya us user ke paas pehle se hai."
    try:
        await bot.send_message(target, f"🎁 Aapko premium mila hai. Valid till {ist(until)}")
    except Exception:
        pass
    return "Premium transfer ho gaya."

async def pre_checkout(_, q):
    payload = getattr(q, "invoice_payload", None) or getattr(q, "payload", "")
    key, _sep, uid = str(payload).partition(":")
    ok = key in PLANS and uid == str(q.from_user.id) and q.total_amount == PLANS[key][2]
    if ok:
        await q.answer(ok=True)
    else:
        await q.answer(ok=False, error_message="Price badal gaya, /premium se dobara karo.")

if hasattr(bot, "on_pre_checkout_query"):
    bot.on_pre_checkout_query()(pre_checkout)
else:
    print("WARNING: this pyrofork version has no Stars support")

paid = filters.create(lambda _, __, m: bool(getattr(m, "successful_payment", None)))

@bot.on_message(paid)
async def stars_paid(_, m):
    p = m.successful_payment
    uid = m.from_user.id
    key = str(getattr(p, "invoice_payload", None) or getattr(p, "payload", "")).split(":")[0]
    charge = (getattr(p, "telegram_payment_charge_id", None)
              or getattr(p, "payment_charge_id", None) or f"{uid}-{m.id}")
    if key not in PLANS:
        return await notify_owners(f"Unknown payment from {uid}: {charge}")
    if not await db.new_payment(f"star:{charge}", uid=uid, plan=key, status="approved"):
        return  # same update delivered twice
    try:
        await grant(uid, PLANS[key][1])
        await notify_owners(f"User {uid} ne {PLANS[key][0]} premium liya.\nTxn: {charge}")
    except Exception as e:
        await notify_owners(f"PAID but premium failed!\nUser {uid}\nTxn {charge}\n{e}")

async def admin_add(args):
    if len(args) != 2 or not all(x.isdigit() for x in args):
        return "Format: USER_ID DAYS"
    until = await grant(int(args[0]), int(args[1]))
    return f"Added. Valid till {ist(until)}"

async def admin_rem(args):
    if len(args) != 1 or not args[0].isdigit():
        return "Format: USER_ID"
    await db.unset_fields(int(args[0]), "premium_until")
    return "Premium hata diya."


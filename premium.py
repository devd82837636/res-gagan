import io
import re
import time
from urllib.parse import quote

from pyrogram import filters

import db
import login
from config import ADMIN_CONTACT, FREE_BATCH_LIMIT, FREE_DAILY_LIMIT, OWNER_ID, PLANS, PREMIUM_BATCH_LIMIT, UPI_ID
from core import Button, Markup, bot, private, states
from lang import tx

def ist(ts):
    return time.strftime("%d-%b-%Y %I:%M %p IST", time.gmtime(ts + 19800))

def day(ts):
    return time.strftime("%d %b %Y", time.gmtime(ts + 19800))

async def price(key):
    """(label, days, stars, inr, discount_percent) with any running offer applied."""
    label, days, stars, inr = PLANS[key]
    pct = await db.get_offer()
    if pct:
        stars, inr = max(1, round(stars * (100 - pct) / 100)), max(1, round(inr * (100 - pct) / 100))
    return label, days, stars, inr, pct

async def plan_text(uid):
    pct = await db.get_offer()
    lines = []
    for key, (label, _d, base_stars, base_inr) in PLANS.items():
        _l, _d2, stars, inr, _p = await price(key)
        upi = ""
        if UPI_ID:
            upi = f"~~₹{base_inr}~~ ₹{inr} UPI | " if pct else f"₹{inr} UPI | "
        lines.append(f"• **{label}**: {upi}{stars} ⭐")
    head = await tx(uid, "plans_head")
    if pct:
        head = await tx(uid, "offer_banner", pct=pct) + "\n\n" + head
    return head + "\n\n" + "\n".join(lines) + "\n\n" + await tx(
        uid, "plans_perks", batch=PREMIUM_BATCH_LIMIT, fbatch=FREE_BATCH_LIMIT, fdaily=FREE_DAILY_LIMIT)

async def plan_markup(uid):
    rows = [[Button(v[0], callback_data=f"pay:plan:{k}") for k, v in PLANS.items()],
            [Button(await tx(uid, "btn_transfer"), callback_data="pay:transfer:x")]]
    if ADMIN_CONTACT:
        rows.append([Button(await tx(uid, "btn_contact"), url=ADMIN_CONTACT)])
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
    await db.set_fields(uid, reminder_ok=True)  # only bought or given premium gets expiry reminders
    try:
        await bot.send_message(uid, await tx(uid, "premium_active", until=ist(until)))
    except Exception:
        pass
    return until

@bot.on_message(filters.command("premium") & private)
async def premium_cmd(_, m):
    uid = m.from_user.id
    states.pop(uid, None)
    await login.abort(uid)
    await m.reply_text(await plan_text(uid), reply_markup=await plan_markup(uid))

@bot.on_message(filters.command("terms") & private)
async def terms_cmd(_, m):
    await m.reply_text(await tx(m.from_user.id, "terms"))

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
        await q.message.reply_text(await tx(uid, "transfer_ask"))
        return await q.answer()

    label, _days, stars, inr, _pct = await price(key)
    if action == "plan":
        rows = []
        if UPI_ID:
            rows.append([Button(await tx(uid, "btn_upi", inr=inr), callback_data=f"pay:upi:{key}")])
        rows.append([Button(await tx(uid, "btn_star", stars=stars), callback_data=f"pay:star:{key}")])
        await q.message.reply_text(await tx(uid, "pay_method", label=label), reply_markup=Markup(rows))
        return await q.answer()

    if action == "upi":
        await q.answer()
        await login.abort(uid)
        states[uid] = ("shot", key)
        caption = await tx(uid, "upi_caption", inr=inr, label=label, upi=UPI_ID)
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
        await q.answer(await tx(uid, "stars_off"), show_alert=True)

async def submit_screenshot(m, key):
    """Forward a UPI screenshot to the owners. Returns (finished, reply)."""
    uid = m.from_user.id
    if not m.photo:
        return False, await tx(uid, "need_shot")
    label, days, _s, inr, _p = await price(key)
    utr = re.search(r"(?<!\d)\d{12}(?!\d)", m.caption or "")
    ref = utr[0] if utr else "s" + m.photo.file_unique_id
    if not await db.new_payment(f"upi:{ref}", uid=uid, days=days, inr=inr, status="pending"):
        return True, await tx(uid, "shot_dup")
    await notify_owners(
        f"💰 UPI payment request\nUser: `{uid}`\nPlan: {label} (₹{inr})\n"
        f"UTR: {utr[0] if utr else 'not given'}\n\nCheck the money in your bank/UPI app before approving.",
        photo=m.photo.file_id,
        reply_markup=Markup([[Button("✅ Approve", callback_data=f"upi:ok:{ref}"),
                              Button("❌ Reject", callback_data=f"upi:no:{ref}")]]))
    return True, await tx(uid, "shot_sent")

@bot.on_callback_query(filters.regex(r"^upi:"))
async def upi_review(_, q):
    if q.from_user.id not in OWNER_ID:
        return await q.answer("Owner only.", show_alert=True)
    _x, action, ref = q.data.split(":", 2)
    record = await db.close_payment(f"upi:{ref}", action == "ok")
    if not record:
        return await q.answer("Already handled.", show_alert=True)
    if action == "ok":
        await grant(record["uid"], record["days"])
    else:
        try:
            await bot.send_message(record["uid"], await tx(record["uid"], "upi_rejected"))
        except Exception:
            pass
    verdict = "APPROVED" if action == "ok" else "REJECTED"
    await q.message.edit_caption(f"{q.message.caption}\n\n{verdict}")
    await q.answer("Done")

async def transfer(uid, text):
    if not text.isdigit() or int(text) == uid:
        return await tx(uid, "transfer_bad")
    target = int(text)
    if not (await db.get_user(target))["joined"]:
        return await tx(uid, "transfer_nostart")
    until = await db.transfer_premium(uid, target)
    if not until:
        return await tx(uid, "transfer_fail")
    try:
        await bot.send_message(target, await tx(target, "transfer_got", until=ist(until)))
    except Exception:
        pass
    return await tx(uid, "transfer_ok")

async def pre_checkout(_, q):
    payload = getattr(q, "invoice_payload", None) or getattr(q, "payload", "")
    key, _sep, uid = str(payload).partition(":")
    ok = key in PLANS and uid == str(q.from_user.id)
    if ok:  # accept the current price and the base price (an offer may have ended meanwhile)
        ok = q.total_amount in (PLANS[key][2], (await price(key))[2])
    if ok:
        await q.answer(ok=True)
    else:
        await q.answer(ok=False, error_message="Price changed, please try again from /premium.")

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
    amount = getattr(p, "total_amount", None) or PLANS[key][2]
    if not await db.new_payment(f"star:{charge}", uid=uid, plan=key, days=PLANS[key][1],
                                stars=amount, status="approved"):
        return  # same update delivered twice
    try:
        await grant(uid, PLANS[key][1])
        await notify_owners(f"User {uid} bought {PLANS[key][0]} premium ({amount} Stars).\nTxn: {charge}")
    except Exception as e:
        await notify_owners(f"PAID but premium failed!\nUser {uid}\nTxn {charge}\n{e}")

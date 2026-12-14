import time

from pyrogram import filters

import db
import login
from config import (ADMIN_CONTACT, FREE_BATCH_LIMIT, FREE_DAILY_LIMIT, OWNER_ID, PLANS,
                    PREMIUM_BATCH_LIMIT, UPI_ID)
from core import Button, Markup, bot, private, states

def ist(ts):
    return time.strftime("%d-%b-%Y %I:%M %p IST", time.gmtime(ts + 19800))

def plan_text():
    lines = [f"{label}: {stars} Stars" + (f" ya Rs {inr} (UPI)" if UPI_ID else "")
             for label, _, stars, inr in PLANS.values()]
    return ("Premium plans:\n" + "\n".join(lines) +
            f"\n\nPremium: unlimited daily posts, {PREMIUM_BATCH_LIMIT} tak batch, custom bot.\n"
            f"Free: {FREE_DAILY_LIMIT} posts/day, batch {FREE_BATCH_LIMIT}.\nKharidne ke liye /pay")

async def notify_owners(text, **kw):
    for owner in OWNER_ID:
        try:
            await bot.send_message(owner, text, **kw)
        except Exception as e:
            print(f"Owner notify failed: {e}")

async def grant(uid, days):
    until = await db.add_premium(uid, days)
    try:
        await bot.send_message(uid, f"Premium active. Valid till {ist(until)}")
    except Exception:
        pass
    return until

@bot.on_message(filters.command("plan") & private)
async def plan_cmd(_, m):
    rows = [[Button("Contact Admin", url=ADMIN_CONTACT)]] if ADMIN_CONTACT else []
    await m.reply_text(plan_text(), reply_markup=Markup(rows) if rows else None)

@bot.on_message(filters.command("terms") & private)
async def terms_cmd(_, m):
    await m.reply_text(
        "Terms:\n1. Sirf wahi content save karo jiska aapko haq ya permission hai.\n"
        "2. Copyright content share karna mana hai; zimmedari user ki hai.\n"
        "3. Galat use par access band ho sakta hai.\n4. Uptime ki guarantee nahi hai.")

@bot.on_message(filters.command("pay") & private)
async def pay_cmd(_, m):
    rows = []
    for key, (label, _d, stars, inr) in PLANS.items():
        row = [Button(f"{label} - {stars} Stars", callback_data=f"pay:star:{key}")]
        if UPI_ID:
            row.append(Button(f"UPI Rs {inr}", callback_data=f"pay:upi:{key}"))
        rows.append(row)
    await m.reply_text("Plan chuno:", reply_markup=Markup(rows))

@bot.on_callback_query(filters.regex(r"^pay:"))
async def pay_click(_, q):
    _x, method, key = q.data.split(":")
    uid = q.from_user.id
    label, days, stars, inr = PLANS[key]
    if method == "upi":
        await login.abort(uid)
        states[uid] = ("utr", key)
        await q.message.reply_text(
            f"Rs {inr} is UPI ID par bhejo: `{UPI_ID}`\n"
            "Payment ke baad 12 digit UTR number yahan bhejo. /cancel se rok sakte ho.")
        return await q.answer()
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

async def submit_utr(m, key):
    utr = (m.text or "").strip()
    if not (utr.isdigit() and len(utr) == 12):
        return "UTR 12 digit ka number hota hai. Dobara bhejo."
    uid = m.from_user.id
    label, _d, _s, inr = PLANS[key]
    if not await db.new_payment(f"upi:{utr}", uid=uid, plan=key, status="pending"):
        return "Ye UTR pehle hi submit ho chuka hai."
    await notify_owners(
        f"UPI request\nUser: {uid}\nPlan: {label} (Rs {inr})\nUTR: {utr}\n"
        "Bank/UPI app me check karke hi approve karo.",
        reply_markup=Markup([[Button("Approve", callback_data=f"upi:ok:{utr}"),
                              Button("Reject", callback_data=f"upi:no:{utr}")]]))
    return "Request admin ko bhej di. Verify hote hi premium active hoga."

@bot.on_callback_query(filters.regex(r"^upi:"))
async def upi_review(_, q):
    if q.from_user.id not in OWNER_ID:
        return await q.answer("Sirf owner ke liye.", show_alert=True)
    _x, action, utr = q.data.split(":")
    record = await db.close_payment(f"upi:{utr}", action == "ok")
    if not record:
        return await q.answer("Ye request pehle hi handle ho chuki hai.", show_alert=True)
    if action == "ok":
        await grant(record["uid"], PLANS[record["plan"]][1])
    else:
        try:
            await bot.send_message(record["uid"], f"UTR {utr} verify nahi hua. Admin se baat karo.")
        except Exception:
            pass
    await q.message.edit_text(q.message.text + ("\n\nAPPROVED" if action == "ok" else "\n\nREJECTED"))
    await q.answer("Done")

async def pre_checkout(_, q):
    payload = getattr(q, "invoice_payload", None) or getattr(q, "payload", "")
    key, _sep, uid = str(payload).partition(":")
    ok = key in PLANS and uid == str(q.from_user.id) and q.total_amount == PLANS[key][2]
    if ok:
        await q.answer(ok=True)
    else:
        await q.answer(ok=False, error_message="Price badal gaya, /pay dobara karo.")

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
        return "Format: <user_id> <days>"
    until = await grant(int(args[0]), int(args[1]))
    return f"Added. Valid till {ist(until)}"

async def admin_rem(args):
    if len(args) != 1 or not args[0].isdigit():
        return "Format: <user_id>"
    await db.unset_fields(int(args[0]), "premium_until")
    return "Premium hata diya."

@bot.on_message(filters.command("transfer") & private)
async def transfer_cmd(_, m):
    uid, args = m.from_user.id, m.command[1:]
    if len(args) != 1 or not args[0].isdigit() or int(args[0]) == uid:
        return await m.reply_text("Use: /transfer <user_id>")
    until = await db.transfer_premium(uid, int(args[0]))
    if not until:
        return await m.reply_text("Transfer nahi hua: aapke paas premium nahi, ya us user ke paas pehle se hai.")
    await m.reply_text("Premium transfer ho gaya.")
    try:
        await bot.send_message(int(args[0]), f"Aapko premium mila hai. Valid till {ist(until)}")
    except Exception:
        pass

@bot.on_message(filters.command(["premium", "status"]) & private)
async def status_cmd(_, m):
    uid = m.from_user.id
    doc = await db.get_user(uid)
    until = doc["premium_until"]
    if uid in OWNER_ID:
        plan = "Owner (unlimited)"
    elif until > time.time():
        days = int((until - time.time()) // 86400) + 1
        plan = f"Premium\nBache din: {days}\nValid till: {ist(until)}"
    else:
        left = max(FREE_DAILY_LIMIT - await db.used_today(uid), 0)
        plan = f"Free\nAaj bacha quota: {left}/{FREE_DAILY_LIMIT}\nUpgrade: /plan"
    await m.reply_text(f"ID: `{uid}`\nPlan: {plan}\n"
                       f"Login: {'Haan' if doc.get('session') else 'Nahi'}\n"
                       f"Custom bot: {'Haan' if doc.get('bot_token') else 'Nahi'}")

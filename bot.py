# -*- coding: utf-8 -*-
"""پادشاه شیرها — ربات بله"""
import os, time, json, random, logging, threading, signal
import requests
from storage import GitHubJSONStore

TOKEN = os.getenv("BALE_BOT_TOKEN", "").strip()
ADMIN_ID = 448424297
NAME = "پادشاه شیرها"
API = "https://tapi.bale.ai/bot" + TOKEN
DB_FILE = "shir_padeshah.json"
S = requests.Session()
S.headers.update({"User-Agent": "ShirPBot/2.0"})
LOCK = threading.RLock()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

DEFAULT = {"name":"","points":0,"bank":0,"roars":0,"level":1,"last_roar":0,
"last_daily":0,"last_lottery":0,"wild_lions":0,"married_to":None,"gifts":0,
"hidden":False,"locked":False,"title":None,"home":False,"duels_won":0,
"roar_upgrade":1,"vip":False,"vip_until":0,"pending_marriage":None,"pending_duel":None}

def load():
    try:
        with open(DB_FILE, encoding="utf-8") as f: d=json.load(f)
    except (OSError, ValueError): d={"users":{},"groups":{},"last_offset":None}
    if "users" not in d: d={"users":d,"groups":{},"last_offset":None}
    d.setdefault("users",{}); d.setdefault("groups",{}); d.setdefault("last_offset",None)
    return d

store = GitHubJSONStore(DB_FILE) if os.getenv("GITHUB_TOKEN") else None
# آخرین نسخهٔ دیتابیس از GitHub پیش از شروع دریافت پیام‌ها بارگذاری می‌شود.
try:
    db = store.load_remote(default=load()) if store else load()
except Exception:
    logging.exception("Could not load latest GitHub database; refusing stale startup")
    raise

def save():
    tmp=DB_FILE+".tmp"
    with open(tmp,"w",encoding="utf-8") as f:
        json.dump(db,f,ensure_ascii=False,separators=(",",":"))
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp,DB_FILE)
    if store:
        store.schedule_commit()

def user(uid):
    u=db["users"].setdefault(str(uid),{})
    for k,v in DEFAULT.items():
        if k not in u: u[k]=v.copy() if isinstance(v,dict) else v
    return u

def api(method, data=None, timeout=12):
    if not TOKEN: raise RuntimeError("BALE_BOT_TOKEN is not configured")
    r=S.post(f"{API}/{method}",json=data or {},timeout=timeout)
    r.raise_for_status()
    out=r.json()
    if not out.get("ok", True): raise RuntimeError(f"Bale API {method}: {out}")
    return out

def send(chat,text,markup=None,reply=None):
    p={"chat_id":chat,"text":text,"parse_mode":"HTML"}
    if markup: p["reply_markup"]=markup
    if reply: p["reply_to_message_id"]=reply
    try: return api("sendMessage",p,8)
    except Exception: logging.exception("sendMessage failed"); return None

def callback(cb_id,text=""):
    try: api("answerCallbackQuery",{"callback_query_id":cb_id,"text":text},5)
    except Exception: pass

def keyboard(uid):
    # منوی شیشه‌ای اصلی با چینش دو ستونه و گزینه‌های کامل‌تر
    rows = [
        [("🦁 غرش کن", "roar"), ("🪪 پروفایل", "profile")],
        [("🎁 شانس روزانه", "daily"), ("🎰 قرعه‌کشی", "lottery")],
        [("🦁⬆️ ارتقای غرش", "upgrade"), ("🏆 برترین‌ها", "top")],
        [("✍️ ماموریت‌ها", "missions"), ("🛍 فروشگاه", "shop")],
        [("🏦 بانک", "bank"), ("📚 قوانین", "rules")],
    ]
    return {"inline_keyboard": [
        [{"text": title, "callback_data": f"{action}:{uid}"} for title, action in row]
        for row in rows
    ]}

WELCOME = """╭━━━━━━━ 👑🦁 ━━━━━━━╮
   <b>پادشاه شیرها</b>
╰━━━━━━━ 🌍 ━━━━━━━╯

🌘 به دشت بزرگ شیرها خوش اومدی!
اینجا هر شیر برای به‌دست آوردن قدرت باید غرش کنه.

━━━━━━━━━━━━━━━━━━

🪙 هر غرش = دریافت غرش‌پوینت
⚡ با بالا رفتن سطح، قوی‌تر می‌شی
🦁 هر ۲۵ غرش گروهی، یک شیر وحشی پیدا می‌شه

━━━━━━━━━━━━━━━━━━

✨ از دکمه‌های شیشه‌ای استفاده کن یا توی گروه بنویس:
▫️ غرش
▫️ پروفایل
▫️ ارتقا
▫️ شانس روزانه
▫️ قرعه‌کشی
▫️ برترین‌ها
▫️ ماموریت‌های شیری
▫️ فروشگاه شیری
▫️ بانک شیری
▫️ قوانین شیری

👑 ببین کی پادشاه این دشته!"""

RULES = """╭━━━━━━━ 📚 ━━━━━━━╮
   <b>قوانین پادشاه شیرها</b>
╰━━━━━━━ 🦁 ━━━━━━━╯

🦁 هر غرش برایت غرش‌پوینت می‌آورد.
⌛️ بین غرش‌ها باید کمی استراحت کنی.
⚡️ هرچه سطح بالاتر برود، زمان انتظار کمتر می‌شود.
🏦 می‌توانی امتیازهایت را در بانک نگه داری.
💍 ازدواج، هدیه و دوئل هم بخشی از زندگی در دشت‌اند.

━━━━━━━━━━━━━━━━━━

🦁 هر ۲۵ غرش در گروه = یک شیر وحشی!

━━━━━━━━━━━━━━━━━━

❤️ خوش بگذره؛ مراقب قلمروت باش!"""

def level(roars):
    if roars<10:return 1
    if roars<25:return 2
    if roars<50:return 3
    if roars<100:return 4
    if roars<200:return 5
    return 5+(roars-200)//150

def vip(u):
    if u["vip"] and u["vip_until"] and time.time()>u["vip_until"]:
        u["vip"]=False; return False
    return bool(u["vip"])

def profile(uid):
    u=user(uid)
    return (f"🪪 پروفایل شیری\n🦁 نام: {u['name'] or 'شیر ناشناس'}\n👑 لقب: {u['title'] or 'ندارد'}"
    f"\n🪙 امتیاز: {u['points']}\n🏦 بانک: {u['bank']}\n🦁 غرش‌ها: {u['roars']}\n⭐ سطح: {u['level']}"
    f"\n🐾 شیر وحشی: {u['wild_lions']}\n⚔️ برد دوئل: {u['duels_won']}\n💍 همسر: {u['married_to'] or 'ندارد'}")

def roar(uid,chat,gid=None):
    u=user(uid); now=time.time(); wait=15 if vip(u) else max(5,30-(u["level"]-1)*2)
    left=wait-(now-u["last_roar"])
    if left>0: send(chat,f"😴 {int(left)+1} ثانیه دیگه صبر کن!"); return
    old=u["level"]; u["roars"]+=1; u["last_roar"]=now
    u["level"]=level(u["roars"]); gain=(10+u["roar_upgrade"]*5)*(2 if vip(u) else 1)
    u["points"]+=gain
    msg=f"🦁 غرشیدی!\n\n🪙 +{gain} غرش‌پوینت\n⭐ سطح {u['level']} | 🪙 {u['points']}"
    if u["level"]>old:
        bonus=u["level"]*50; u["points"]+=bonus; msg+=f"\n🎉 ارتقای سطح! +{bonus}"
    if gid:
        g=db["groups"].setdefault(str(gid),{"roars":0,"wild_lions":0}); g["roars"]+=1
        if g["roars"]%25==0:
            g["wild_lions"]+=1; u["wild_lions"]+=1; msg+="\n🦁✨ یک شیر وحشی پیدا شد!"
    save(); send(chat,msg)

def daily(uid,chat,lottery=False):
    u=user(uid); key="last_lottery" if lottery else "last_daily"; period=43200 if lottery else 86400
    left=period-(time.time()-u[key])
    if left>0: send(chat,f"😴 {int(left//3600)} ساعت و {int(left%3600//60)} دقیقه دیگه."); return
    prize=random.choice([100,200,500,1000,2000,5000] if lottery else [50,100,150,200,300,500])
    if vip(u): prize*=2
    u[key]=time.time(); u["points"]+=prize; save()
    send(chat,f"🎉 جایزه گرفتی! +{prize} 🪙\nموجودی: {u['points']}")

def target_from(msg,parts):
    replied = msg.get("reply_to_message") or {}
    replied_sender = replied.get("from")
    if isinstance(replied_sender, dict) and replied_sender.get("id") is not None:
        return str(replied_sender["id"])
    if len(parts)>1 and parts[1].startswith("@"):
        name=parts[1][1:].lower()
        for k,v in db["users"].items():
            if v.get("username","").lower()==name: return k
    return None

def upgrade_menu(uid, chat):
    u = user(uid)
    current = u["roar_upgrade"]
    cost = current * 100
    if current >= 10:
        send(chat, "╭━━━━━━━ 🦁⬆️ ━━━━━━━╮\n<b>ارتقای غرش</b>\n╰━━━━━━━━━━━━━━━━━━╯\n\n👑 غرش تو به حداکثر قدرت رسیده!\n\n━━━━━━━━━━━━━━━━━━", keyboard(uid))
        return
    send(chat, f"╭━━━━━━━ 🦁⬆️ ━━━━━━━╮\n<b>ارتقای غرش</b>\n╰━━━━━━━━━━━━━━━━━━╯\n\n🦁 سطح فعلی: {current}\n✨ سطح بعدی: {current + 1}\n🪙 هزینه: {cost} غرش‌پوینت\n\n━━━━━━━━━━━━━━━━━━\n\n👇 برای ارتقا دکمه شیشه‌ای زیر رو بزن!", {"inline_keyboard":[[{"text":"🦁⬆️ ارتقا بده","callback_data":f"do_upgrade:{uid}"}],[{"text":"🔙 برگشت","callback_data":f"back:{uid}"}]]})

def do_upgrade(uid, chat):
    u = user(uid)
    cost = u["roar_upgrade"] * 100
    if u["roar_upgrade"] >= 10:
        send(chat, "👑 غرش تو به بالاترین سطح رسیده!")
    elif u["points"] < cost:
        send(chat, f"😿 امتیازت کافی نیست!\n🪙 امتیاز لازم: {cost}\n🪙 موجودی تو: {u['points']}")
    else:
        u["points"] -= cost
        u["roar_upgrade"] += 1
        save()
        send(chat, f"╭━━━━━━━ 🎉 ━━━━━━━╮\n<b>ارتقا موفق بود!</b>\n╰━━━━━━━━━━━━━━━━━━╯\n\n🦁 سطح ارتقا: {u['roar_upgrade']}\n🪙 امتیاز باقی‌مانده: {u['points']}\n\n━━━━━━━━━━━━━━━━━━", keyboard(uid))

def handle(msg):
    # Channel posts, anonymous-admin messages and service updates may not have
    # a normal "from" user. Ignore them safely instead of crashing the poller.
    chat_obj = msg.get("chat") or {}
    sender = msg.get("from")
    if not chat_obj.get("id"):
        logging.info("Ignoring message without chat id")
        return
    if not isinstance(sender, dict) or sender.get("id") is None:
        logging.info("Ignoring non-user message (chat=%s, keys=%s)",
                     chat_obj.get("id"), ",".join(msg.keys()))
        return
    chat=chat_obj["id"]; typ=chat_obj.get("type","private"); uid=str(sender["id"])
    text=(msg.get("text") or msg.get("caption") or "").strip(); parts=text.split(); low=text.lower()
    u=user(uid); u["name"]=sender.get("first_name",""); u["username"]=sender.get("username","")
    if low.startswith("/start"):
        send(chat,WELCOME,keyboard(uid)); save(); return
    if low.startswith("/givevip") and int(uid)==ADMIN_ID:
        if len(parts)>1:
            try:
                t=user(int(parts[1])); days=max(1,min(365,int(parts[2]) if len(parts)>2 else 30))
                t["vip"]=True;t["vip_until"]=time.time()+days*86400;save();send(chat,f"VIP برای {days} روز فعال شد.")
            except Exception: send(chat,"فرمت: /givevip USER_ID [DAYS]")
        return
    if low.startswith("/coingereftamdayii") and int(uid)==ADMIN_ID:
        try: u["points"]+=max(0,int(parts[1]));save()
        except Exception: pass
        return
    # این فرمان متنی باید در خصوصی و گروه هر دو جواب بدهد.
    if text in ("ارتقا", "ارتقای غرش", "ارتقا غرش", "ارتقاء", "ارتقاء غرش"):
        upgrade_menu(uid, chat); return
    if typ=="private": return
    gid=chat
    if text in ("غرش","roar"): roar(uid,chat,gid); return
    if text in ("ماموریت‌های شیری", "ماموریت ها", "ماموریت"):
        send(chat, "╭━━━━━━━ ✍️ ━━━━━━━╮\n<b>ماموریت‌های شیری</b>\n╰━━━━━━━━━━━━━━━━━━╯\n\n🦁 غرش کن و امتیاز جمع کن!\n━━━━━━━━━━━━━━━━━━\n🎯 ماموریت‌ها در حال گسترش‌اند.", keyboard(uid)); return
    if text in ("فروشگاه شیری", "فروشگاه"):
        send(chat, "╭━━━━━━━ 🛍 ━━━━━━━╮\n<b>فروشگاه استایل</b>\n╰━━━━━━━━━━━━━━━━━━╯\n\n🎨 استایل‌های شیری به‌زودی!", keyboard(uid)); return
    if text in ("بانک شیری", "بانک"):
        send(chat, f"╭━━━━━━━ 🏦 ━━━━━━━╮\n<b>بانک شیری</b>\n╰━━━━━━━━━━━━━━━━━━╯\n\n🪙 کیف پول: {u['points']}\n🏦 سپرده: {u['bank']}\n\n━━━━━━━━━━━━━━━━━━\nبرای واریز: /deposit مبلغ\nبرای برداشت: /withdraw مبلغ", keyboard(uid)); return
    if text in ("قوانین شیری", "قوانین"): send(chat, RULES, keyboard(uid)); return
    if text in ("پروفایل","غرش‌هام","غرش هام","غرشام"): send(chat,profile(uid),keyboard(uid)); return
    if text in ("شانس روزانه","daily"): daily(uid,chat); return
    if text in ("قرعه‌کشی","lottery"): daily(uid,chat,True); return
    if text in ("برترین‌ها","top"):
        top=sorted(db["users"].items(),key=lambda x:x[1].get("points",0),reverse=True)[:10]
        send(chat,"🏆 برترین‌ها\n"+"\n".join(f"{i}. {v.get('name') or 'ناشناس'} — {v.get('points',0)} 🪙" for i,(k,v) in enumerate(top,1)));return
    if text in ("قوانین شیری","قوانین"): send(chat,"🦁 هر غرش امتیاز دارد. کول‌داون با سطح کمتر می‌شود. هر ۲۵ غرش گروهی یک شیر وحشی می‌آورد.");return
    if low.startswith("/deposit") or low.startswith("/withdraw"):
        try:
            amount=int(parts[1])
            if amount<=0: raise ValueError()
            if low.startswith("/deposit") and amount<=u["points"]: u["points"]-=amount;u["bank"]+=amount
            elif low.startswith("/withdraw") and amount<=u["bank"]: u["bank"]-=amount;u["points"]+=amount
            else: send(chat,"موجودی کافی نیست.");return
            save();send(chat,f"عملیات انجام شد. امتیاز: {u['points']} | بانک: {u['bank']}")
        except Exception: send(chat,"مبلغ را درست وارد کن.")
        return
    if low.startswith("/title "): u["title"]=text.split(maxsplit=1)[1][:40];save();send(chat,"لقب ثبت شد.");return
    if low=="/hide": u["hidden"]=not u["hidden"];save();send(chat,f"مخفی: {u['hidden']}");return
    if low=="/lock": u["locked"]=not u["locked"];save();send(chat,f"قفل: {u['locked']}");return
    if low.startswith("/gift"):
        target=target_from(msg,parts)
        try: amount=int(parts[2]) if len(parts)>2 else 10
        except Exception: amount=10
        if not target or target==uid or amount<=0 or u["points"]<amount: send(chat,"روی پیام کاربر ریپلای کن: /gift [مبلغ]");return
        t=user(target);u["points"]-=amount;t["points"]+=amount;u["gifts"]+=1;save();send(chat,f"🎁 {amount} امتیاز هدیه دادی!");return
    if low.startswith("/marry"):
        target=target_from(msg,parts)
        if not target or target==uid: send(chat,"روی پیام طرف ریپلای کن و /marry بفرست.");return
        t=user(target);t["pending_marriage"]=uid;save();send(chat,"💍 درخواست ازدواج فرستاده شد؛ طرف مقابل باید /acceptmarry بزند.");return
    if low=="/acceptmarry":
        proposer=u.get("pending_marriage")
        if not proposer: send(chat,"درخواستی نداری.");return
        if u["married_to"] or user(proposer)["married_to"]: send(chat,"یکی از شما متأهل است.");return
        u["married_to"]=proposer;user(proposer)["married_to"]=uid;u["pending_marriage"]=None;save();send(chat,"💍 ازدواج ثبت شد!");return
    if low=="/divorce":
        ex=u["married_to"]
        if not ex: send(chat,"ازدواج نکردی.");return
        u["married_to"]=None;user(ex)["married_to"]=None;save();send(chat,"💔 طلاق ثبت شد.");return
    if low.startswith("/home"):
        if u["home"]: send(chat,"خونه داری.");return
        if u["points"]<500: send(chat,"برای خونه ۵۰۰ امتیاز لازمه.");return
        u["points"]-=500;u["home"]=True;save();send(chat,"🏠 خونه شیری ساخته شد!");return
    if low.startswith("/duel"):
        target=target_from(msg,parts)
        if not target or target==uid: send(chat,"روی پیام حریف ریپلای کن و /duel بفرست.");return
        user(target)["pending_duel"]=uid;save();send(chat,"⚔️ چالش فرستاده شد؛ حریف /acceptduel یا /declineduel بزند.");return
    if low=="/acceptduel":
        challenger=u.get("pending_duel")
        if not challenger: send(chat,"چالشی نداری.");return
        winner=random.choice([uid,challenger]);user(challenger)["pending_duel"]=None
        user(winner)["duels_won"]+=1;user(winner)["points"]+=50;save()
        send(chat,f"⚔️ دوئل تمام شد! برنده: {user(winner)['name']} +۵۰ امتیاز");return
    if low=="/declineduel":
        u["pending_duel"]=None;save();send(chat,"چالش رد شد.");return

def handle_callback(cb):
    callback(cb["id"])
    uid=str(cb["from"]["id"]); chat=cb["message"]["chat"]["id"]; data=cb.get("data","")
    action,_,owner=data.partition(":")
    if owner and owner!=uid: callback(cb["id"],"این دکمه برای تو نیست!");return
    if action=="roar": roar(uid,chat,chat)
    elif action=="profile": send(chat,profile(uid),keyboard(uid))
    elif action=="daily": daily(uid,chat)
    elif action=="lottery": daily(uid,chat,True)
    elif action=="top":
        top=sorted(db["users"].items(),key=lambda x:x[1].get("points",0),reverse=True)[:10]
        send(chat,"🏆 برترین‌ها\n"+"\n".join(f"{i}. {v.get('name') or 'ناشناس'} — {v.get('points',0)}" for i,(k,v) in enumerate(top,1)))
    elif action=="upgrade": upgrade_menu(uid, chat)
    elif action=="do_upgrade": do_upgrade(uid, chat)
    elif action=="back": send(chat, WELCOME, keyboard(uid))
    elif action=="missions": send(chat, "╭━━━━━━━ ✍️ ━━━━━━━╮\n<b>ماموریت‌های شیری</b>\n╰━━━━━━━━━━━━━━━━━━╯\n\n🦁 غرش کن و امتیاز جمع کن!\n━━━━━━━━━━━━━━━━━━", keyboard(uid))
    elif action=="shop": send(chat, "╭━━━━━━━ 🛍 ━━━━━━━╮\n<b>فروشگاه استایل</b>\n╰━━━━━━━━━━━━━━━━━━╯\n\n🎨 استایل‌های شیری به‌زودی!", keyboard(uid))
    elif action=="bank": send(chat,f"🏦 موجودی: {user(uid)['points']} | بانک: {user(uid)['bank']}")
    elif action=="rules": send(chat,"🦁 هر غرش امتیاز دارد؛ هر ۲۵ غرش گروهی یک شیر وحشی می‌آورد.")

STOP = threading.Event()

def _request_shutdown(signum, frame):
    logging.warning("Received shutdown signal %s; finishing current update", signum)
    STOP.set()

def main():
    if not TOKEN: raise SystemExit("Set BALE_BOT_TOKEN in GitHub Actions Secrets.")
    if store and not (store.token and store.repo):
        raise SystemExit("GitHub persistence requires GITHUB_TOKEN and GITHUB_REPOSITORY.")
    signal.signal(signal.SIGTERM,_request_shutdown)
    signal.signal(signal.SIGINT,_request_shutdown)
    offset=db.get("last_offset")
    logging.info("%s started; users=%d; latest remote database loaded",NAME,len(db["users"]))
    try:
        while not STOP.is_set():
            try:
                r=S.get(f"{API}/getUpdates",params={"offset":offset,"timeout":25},timeout=35)
                r.raise_for_status(); payload=r.json()
                if not payload.get("ok",True): raise RuntimeError(payload)
                for upd in payload.get("result",[]):
                    if STOP.is_set(): break
                    offset=upd["update_id"]+1
                    try:
                        with LOCK:
                            if "message" in upd: handle(upd["message"])
                            elif "callback_query" in upd: handle_callback(upd["callback_query"])
                            db["last_offset"]=offset
                            save()
                    except Exception: logging.exception("update %s failed",upd.get("update_id"))
            except requests.RequestException:
                logging.exception("poll network error"); STOP.wait(2)
            except Exception:
                logging.exception("poll failed"); STOP.wait(2)
    finally:
        if store:
            logging.info("Flushing final database snapshot to GitHub...")
            if not store.flush(timeout=60):
                logging.error("Final database flush failed: %s",store._last_error)
            store.close()
        S.close()
        logging.info("Bot stopped")

if __name__=="__main__":
    main()

import json
import os

import requests
import streamlit as st
from openai import APIError, OpenAI

from weather import city_label, find_cities, today

st.set_page_config(page_title="星天气衣橱", page_icon="✦", layout="centered")
SIGNS = dict(zip(
    "白羊 金牛 双子 巨蟹 狮子 处女 天秤 天蝎 射手 摩羯 水瓶 双鱼".split(),
    "热烈红 暖棕质感 轻快撞色 奶油柔软 暖金点缀 清爽利落 温柔低饱和 冷调深色 轻户外 深灰极简 冷色不对称 雾蓝叠穿".split(),
))
PARTS = ("上衣", "下装", "鞋子", "配饰")
OUTFIT_FIELDS = (*PARTS, "主色调", "天气理由", "寄语")
PROVIDERS = {"CloseAI": "https://api.openai-proxy.org/v1", "OpenAI 官方": "https://api.openai.com/v1"}
GREETING = "你好！告诉我你在哪座城市、是什么星座。我会先查天气，再给你搭一套今天能穿出门的衣服。"
PARSE = """你是星天气衣橱的对话意图解析器。根据最新用户消息、最近对话和已确认条件，
返回 JSON 对象，字段为 action、city、sign、detail、weather、scope。
action 取 outfit（生成或补充条件）、revise（修改当前穿搭）、prompt（要绘图提示词）、
retry（继续或重试刚才的请求）、help（与穿搭无关或意图不明）。
city 是用户明确提供的查询地点，包含省市等消歧信息，未提供则为 null。
sign 是用户明确提供的中文星座名称（不含「座」），未提供则为 null。
detail 是本轮提到的场合、时段、偏好、运势词或已有单品等补充条件，用简短中文描述，无则为 null。
weather 只在用户明确提供温度和天气现象时填写，为包含最低温、最高温、天气的对象，单个温度上下限相等。
最低温和最高温是摄氏数字，天气是简短中文。没有明确给出完整天气时填 null，禁止猜测。
scope 只在用户明确只想改一个单品时填写上衣、下装、鞋子或配饰之一，其余填 null。
如果用户要为新的城市、星座或天气生成整套搭配，action 用 outfit。只解析，不生成搭配。"""
STYLIST = """你是星天气衣橱的穿搭顾问。根据传入的真实天气条件搭一套日常可穿的 OOTD。
按气温、温差、雨雪和用户限制决定厚薄、外套和鞋，再结合星座气质选色。星座只用作风格灵感。
已有单品、场合、怕冷程度或步行需求优先。只给一套。各单品写清颜色、款式与材质。
返回一个 JSON 对象，键为上衣、下装、鞋子、配饰、主色调、天气理由、寄语，值都为非空中文字符串。
主色调至多三色。天气理由和寄语各一句。修改时遵守指定修改范围，避免改动无关单品。
不要猜测输入中未给出的天气或运势。"""


def call_model(client, instructions, payload):
    response = client.responses.create(
        model=model, instructions=instructions, input=json.dumps(payload, ensure_ascii=False),
        text={"format": {"type": "json_object"}}, store=False,
    )
    data = json.loads(response.output_text)
    if not isinstance(data, dict):
        raise ValueError("模型返回的格式不完整")
    return data


def generate(client, brief, previous=None, revision="", scope=None):
    outfit = call_model(client, STYLIST, {
        "条件": brief, "当前穿搭": previous, "修改要求": revision, "修改范围": scope,
    })
    if not all(isinstance(outfit.get(field), str) and outfit[field].strip() for field in OUTFIT_FIELDS):
        raise ValueError("模型返回的搭配不完整")
    if previous and scope in PARTS:
        outfit.update({part: previous[part] for part in PARTS if part != scope})
        outfit["寄语"] = previous["寄语"]
    return {field: outfit[field].strip() for field in OUTFIT_FIELDS}


def manual_weather(value):
    if not isinstance(value, dict):
        return None
    low, high, kind = (value.get(field) for field in ("最低温", "最高温", "天气"))
    if (type(low) in (int, float) and type(high) in (int, float)
            and -80 <= low <= high <= 65 and isinstance(kind, str) and kind.strip()):
        return {"最低温": low, "最高温": high, "天气": kind.strip(), "来源": "用户填写"}
    raise ValueError("请提供合理的摄氏温度和天气，例如「12 到 18 度，下雨」。")


def find_location(query):
    cities = find_cities(query)
    if not cities and " " in query:
        cities = find_cities(query.split()[0])
    query_name = query.casefold().removesuffix("市")
    exact = [city for city in cities if city["name"].casefold().removesuffix("市") == query_name]
    if len(exact) == 1:
        return exact[0]
    if len(cities) == 1:
        return cities[0]
    # Open-Meteo orders results by relevance. Use the top match for everyday city names.
    return cities[0] if cities else None


def drawing_prompt(outfit, weather):
    garments = "；".join(f"{part}：{outfit[part]}" for part in PARTS)
    return (f"俯拍平铺 OOTD，{garments}。{weather['天气']}氛围的自然光，"
            "浅色无纹理背景，服饰彼此分开，留白均匀，突出面料纹理与实际颜色，"
            "时尚服装编辑摄影，无人物，无文字，无水印。")


def render(message):
    with st.chat_message(message["role"]):
        if message.get("code"):
            st.write("这套搭配的绘图提示词，可以直接复制。")
            st.code(message["content"], language=None)
        elif message["role"] == "assistant":
            st.markdown(message["content"])
        else:
            st.text(message["content"])


def reply(text, *, code=False):
    message = {"role": "assistant", "content": text, "code": code}
    state.messages.append(message)
    render(message)


def handle(client, prompt):
    recent = [{"role": item["role"], "content": item["content"]} for item in state.messages[-8:-1]
              if not item.get("code")]
    intent = call_model(client, PARSE, {
        "最新消息": prompt, "最近对话": recent, "已确认条件": state.brief,
        "已有穿搭": bool(state.outfit),
    })
    action = intent.get("action")
    if action == "prompt":
        if state.outfit:
            reply(drawing_prompt(state.outfit, state.outfit_weather), code=True)
        else:
            reply("先搭一套衣服，我就能给你生成这套穿搭的绘图关键词。")
        return
    if action not in ("outfit", "revise", "retry"):
        reply("你可以告诉我城市、星座和出门场合，也可以让我修改当前搭配或给你绘图关键词。")
        return

    brief = state.brief.copy()
    city = intent.get("city")
    sign = intent.get("sign")
    weather = manual_weather(intent.get("weather"))
    detail = intent.get("detail")
    if isinstance(city, str) and city.strip() and city.strip() != brief.get("城市查询"):
        brief.update({"城市查询": city.strip(), "城市": city.strip(), "天气": None})
    if isinstance(sign, str) and sign.removesuffix("座") in SIGNS:
        sign = sign.removesuffix("座")
        brief.update({"星座": sign + "座", "风格": SIGNS[sign]})
    if weather:
        brief["天气"] = weather
    if isinstance(detail, str) and detail.strip() and not (action == "revise" and state.outfit):
        brief["补充条件"] = "。".join(dict.fromkeys(filter(None, [brief.get("补充条件"), detail.strip()])))
    state.brief = brief

    missing = []
    if not brief.get("城市查询") and not brief.get("天气"):
        missing.append("所在城市或当地天气")
    if not brief.get("星座"):
        missing.append("星座")
    if missing:
        reply(f"再告诉我{'和'.join(missing)}，我就可以为你搭配。")
        return

    try:
        if not brief.get("天气"):
            with st.status("正在查询 Open-Meteo", expanded=False) as status:
                location = find_location(brief["城市查询"])
                if location is None:
                    status.update(label="没有找到这个地点", state="error")
                    reply("没找到这座城市。你可以补充省份，或直接说「12 到 18 度，下雨」。")
                    return
                brief.update({"城市": city_label(location), "天气": today(location)})
                status.update(label="已查询当地天气", state="complete")
    except (requests.RequestException, ValueError, KeyError, IndexError):
        reply("天气服务暂时连不上。你可以告诉我当地气温和天气，比如「12 到 18 度，下雨」。")
        return

    revising = action == "revise" and state.outfit and brief["天气"] == state.outfit_weather
    scope = intent.get("scope")
    with st.spinner("正在搭配…"):
        outfit = generate(client, brief, state.outfit if revising else None,
                          prompt if revising else "", scope if revising and scope in PARTS else None)
    state.outfit, state.outfit_weather = outfit, brief["天气"]
    snapshot = brief["天气"]
    heading = (f"**{brief.get('城市', '当地')} · {snapshot['天气']} · "
               f"{snapshot['最低温']}–{snapshot['最高温']} °C · {brief['星座']}**\n\n")
    source = f"{snapshot['来源']} {snapshot.get('日期', '')}".strip()
    items = "\n".join(f"- **{field}**　{outfit[field]}" for field in (*PARTS, "主色调"))
    reply(f"{heading}{items}\n\n{outfit['天气理由']}（{source}）\n\n*{outfit['寄语']}*")


state = st.session_state
state.setdefault("messages", [{"role": "assistant", "content": GREETING}])
state.setdefault("brief", {})
state.setdefault("outfit", None)
state.setdefault("outfit_weather", None)
state.setdefault("pending", None)

with st.sidebar:
    st.header("模型连接")
    provider = st.selectbox("API 平台", PROVIDERS)
    model = st.selectbox("模型", ["gpt-4o-mini", "gpt-4.1-mini"])
    env_key = os.getenv("OPENAI_API_KEY" if provider == "OpenAI 官方" else "CLOSEAI_API_KEY", "")
    key = st.text_input("API Key", type="password", key=f"key_{provider}").strip() or env_key.strip()
    st.caption(f"模型请求发往 {PROVIDERS[provider]}")
    if st.button("开始新对话"):
        for field in ("messages", "brief", "outfit", "outfit_weather", "pending"):
            del state[field]
        st.rerun()

st.title("星天气衣橱")
st.caption("每天的穿搭，先看天气，再用星座选风格。")
if not key:
    st.info("在左侧填入对应平台的 API Key，就可以开始和衣橱顾问聊天。")

for message in state.messages:
    render(message)

if state.outfit and st.button("生成配图关键词"):
    reply(drawing_prompt(state.outfit, state.outfit_weather), code=True)

chat = st.chat_input("比如：我在杭州，天秤座，今天上课穿什么？", key="wardrobe_chat", max_chars=600)
if chat and chat.strip():
    prompt = chat.strip()
    message = {"role": "user", "content": prompt}
    state.messages.append(message)
    render(message)
    if not key:
        state.pending = prompt
        reply("我记下了。填好左侧的 API Key 后，在这里说「继续」。")
    else:
        if state.pending and prompt.strip("。！!") in {"继续", "重试", "再试一次"}:
            prompt = state.pending
        try:
            with OpenAI(api_key=key, base_url=PROVIDERS[provider], timeout=35, max_retries=0) as client:
                handle(client, prompt)
            state.pending = None
        except APIError as error:
            state.pending = prompt
            code = getattr(error, "status_code", None)
            if code == 401:
                reply("API 返回 401。请确认 Key 来自左侧所选平台，填好后发「继续」。")
            else:
                reply(f"模型调用失败（{code or '连接问题'}）。检查网络、余额或模型权限后，可以发「重试」。")
        except ValueError:
            state.pending = prompt
            reply("这次没有收到完整的搭配结果。你可以发「重试」。")


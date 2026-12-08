import json
import os

import requests
import streamlit as st
from openai import APIError, OpenAI

from weather import city_label, find_cities, today

st.set_page_config(page_title="星天气衣橱", page_icon="✦", layout="wide")
SIGNS = dict(zip(
    "白羊 金牛 双子 巨蟹 狮子 处女 天秤 天蝎 射手 摩羯 水瓶 双鱼".split(),
    "热烈红 暖棕质感 轻快撞色 奶油柔软 暖金点缀 清爽利落 温柔低饱和 冷调深色 轻户外 深灰极简 冷色不对称 雾蓝叠穿".split(),
))
PARTS = ("上衣", "下装", "鞋子", "配饰")
PROVIDERS = {"OpenAI 官方": "https://api.openai.com/v1", "CloseAI": "https://api.openai-proxy.org/v1"}
SYSTEM = """你是星天气衣橱的穿搭顾问。根据传入的真实天气条件搭一套日常可穿的 OOTD。
按气温、温差、雨雪和用户限制决定厚薄、外套和鞋，再结合星座气质选色。星座只用作风格灵感。
已有单品、场合、怕冷程度或步行需求优先。只给一套。各单品写清颜色、款式与材质。
返回一个 JSON 对象，键为上衣、下装、鞋子、配饰、主色调、天气理由、寄语，值都为非空中文字符串。
主色调至多三色。天气理由和寄语各一句。修改时遵守指定修改范围，避免改动无关单品。
不要猜测输入中未给出的天气或运势。"""


def generate(brief, previous=None, revision="", scope=""):
    request = {"条件": brief, "当前穿搭": previous, "修改要求": revision, "修改范围": scope}
    with OpenAI(api_key=key, base_url=PROVIDERS[provider], timeout=35, max_retries=0) as client:
        response = client.responses.create(
            model=model, instructions=SYSTEM, input=json.dumps(request, ensure_ascii=False),
            text={"format": {"type": "json_object"}}, store=False,
        )
    outfit = json.loads(response.output_text)
    keys = (*PARTS, "主色调", "天气理由", "寄语")
    if not isinstance(outfit, dict) or not all(isinstance(outfit.get(k), str) and outfit[k].strip() for k in keys):
        raise ValueError("模型返回的搭配不完整，请重试。")
    if previous and scope in PARTS:
        outfit.update({part: previous[part] for part in PARTS if part != scope})
        outfit["寄语"] = previous["寄语"]
    return {k: outfit[k].strip() for k in keys}


def show_model_error(error):
    code = getattr(error, "status_code", None)
    if code == 401:
        st.error("API 返回 401。请确认 Key 来自左侧所选平台。")
    elif isinstance(error, APIError):
        st.error(f"模型调用失败（{code or '连接问题'}）。请检查网络、模型权限或余额，再试一次。")
    else:
        st.error("模型返回的搭配格式不完整，请再试一次。")


def drawing_prompt(outfit, weather):
    garments = "；".join(f"{part}：{outfit[part]}" for part in PARTS)
    return (f"俯拍平铺 OOTD，{garments}。{weather['天气']}氛围的自然光，"
            "浅色无纹理背景，服饰彼此分开，留白均匀，突出面料纹理与实际颜色，时尚服装编辑摄影，无人物，无文字，无水印。")


state = st.session_state
for name, default in {"cities": [], "forecast": None, "result": None, "prompt": None}.items():
    if name not in state:
        state[name] = default

with st.sidebar:
    st.header("模型连接")
    provider = st.selectbox("API 平台", PROVIDERS)
    model = st.selectbox("模型", ["gpt-4o-mini", "gpt-4.1-mini"])
    env_key = os.getenv("OPENAI_API_KEY", "") if provider == "OpenAI 官方" else os.getenv("CLOSEAI_API_KEY", "")
    key = st.text_input("API Key", type="password", key=f"key_{provider}").strip() or env_key.strip()
    st.caption(f"模型请求发往 {PROVIDERS[provider]}。星座用于选择搭配风格。")

st.title("星天气衣橱")
st.caption("按今天的天气穿得舒服，再用星座选颜色和风格。")
left, right = st.columns([1, 1.45], gap="large")
with left:
    st.subheader("今天怎么出门")
    source = st.radio("天气输入", ["按城市查询", "手动填写"], horizontal=True)
    location = st.text_input("城市", placeholder="杭州")
    city_query = location.strip()
    if source == "按城市查询":
        if st.button("查询城市", disabled=not city_query):
            state.cities, state.forecast = [], None
            try:
                with st.spinner("正在查询 Open-Meteo…"):
                    state.cities = find_cities(city_query)
                state.city_query = city_query
                if not state.cities:
                    st.warning("没有找到城市。可试拼音，或切换到手动天气。")
            except (requests.RequestException, ValueError):
                st.warning("天气服务暂不可用。可以切换到手动填写。")
        weather = None
        if state.cities and state.get("city_query") == city_query:
            cities = state.cities
            labels = [city_label(city) for city in cities]
            index = st.selectbox("确认地点", range(len(cities)), format_func=labels.__getitem__)
            city = cities[index]
            if st.button("获取今日天气"):
                state.forecast = None
                try:
                    state.forecast = (city["id"], today(city))
                except (requests.RequestException, ValueError, KeyError):
                    st.warning("天气服务暂不可用。可以切换到手动填写。")
            if state.forecast and state.forecast[0] == city["id"]:
                weather = state.forecast[1]
                city_query = city_label(city)
                st.success(f"{weather['日期']} · {weather['天气']} · {weather['最低温']}–{weather['最高温']} °C")
    else:
        low, high = st.columns(2)
        minimum = low.number_input("最低温 °C", -80, 65, 12)
        maximum = high.number_input("最高温 °C", -80, 65, 18)
        condition = st.selectbox("天气", ["晴", "多云", "阴", "雨", "雪", "雾", "雷暴"])
        weather = {"最低温": minimum, "最高温": maximum, "天气": condition, "来源": "用户填写"}
        if minimum > maximum:
            st.warning("最高温应大于或等于最低温。")
            weather = None
    sign = st.selectbox("星座", list(SIGNS), index=6, format_func=lambda item: item + "座")
    detail = st.text_area("场合、出门时段、运势词或已有单品（可选）",
                          placeholder="早晚通勤，要步行二十分钟。只有黑色防水运动鞋。", max_chars=600)
    if not key:
        st.caption("在左侧填入对应平台的 API Key，即可生成穿搭。")
    if st.button("生成今日 OOTD", type="primary", disabled=not (weather and key)):
        brief = {"城市": city_query or "用户未提供", "天气": weather, "星座": sign + "座",
                 "风格": SIGNS[sign], "补充条件": detail.strip()}
        try:
            with st.spinner("正在搭配…"):
                outfit = generate(brief)
            state.result, state.prompt = (brief, outfit), None
        except (APIError, ValueError) as error:
            show_model_error(error)

with right:
    st.subheader("今日 OOTD")
    if not state.result:
        st.info("填写城市天气、选择星座，再生成你的搭配。")
    else:
        brief, outfit = state.result
        snapshot = brief["天气"]
        with st.container(border=True):
            st.caption(f"{brief['城市']} · {snapshot['天气']} · {snapshot['最低温']}–{snapshot['最高温']} °C · {brief['星座']} · {snapshot['来源']}")
            for field, value in outfit.items():
                st.markdown(f"**{field}**")
                st.write(value)
        with st.form("revision", clear_on_submit=True):
            scope = st.selectbox("修改范围", ["按描述调整", *PARTS])
            revision = st.text_input("想怎么改", placeholder="我只有白色运动鞋", max_chars=400)
            revise = st.form_submit_button("调整这套穿搭", disabled=not key)
        if revise and revision.strip():
            try:
                with st.spinner("正在修改…"):
                    updated = generate(brief, outfit, revision.strip(), scope)
                state.result, state.prompt = (brief, updated), None
                st.rerun()
            except (APIError, ValueError) as error:
                show_model_error(error)
        if st.button("生成配图关键词"):
            state.prompt = drawing_prompt(outfit, snapshot)
        if state.prompt:
            st.code(state.prompt, language=None, wrap_lines=True)

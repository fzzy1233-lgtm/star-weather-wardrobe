# 星天气衣橱

输入城市和星座，生成符合当天温度和雨雪状况的 OOTD。天气工具使用 Open-Meteo 的城市搜索和当地当天预报，天气查不到时可以手填。星座或自行填写的运势词只用于决定颜色和风格。

## 本地运行

需要 Python 3.11 及以上。在项目文件夹打开终端，依次运行：

```powershell
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

在左栏选择 OpenAI 官方或 CloseAI，填入对应平台的 API Key。模型使用 OpenAI Responses API。项目也读取与平台对应的 `OPENAI_API_KEY` 或 `CLOSEAI_API_KEY` 环境变量。

## 演示流程

1. 输入「杭州」并查询城市，选中正确地点，再获取今日天气。也可以切换到手动天气，填写 12–18°C 和雨。
2. 选择天秤座，在备注填「早晚通勤，步行二十分钟」，生成今日 OOTD。
3. 把修改范围选为「鞋子」，输入「我只有黑色防水运动鞋」。程序保留另外三件单品。
4. 点「生成配图关键词」，复制当前搭配对应的俯拍平铺图提示词。

天气查询只将城市或坐标发给 Open-Meteo。模型生成时，将天气、搭配条件和修改要求发给所选平台。提交 GitHub 时上传项目文件即可，API Key 在运行时填写。

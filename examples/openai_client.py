from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8787/v1", api_key="local")

result = client.images.generate(
    model="doubao-image",
    prompt="一只橘猫坐在窗台上，水彩插画风格",
    n=1,
)
print(result.data[0].url)

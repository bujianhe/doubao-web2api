from doubao_web2api import Settings, generate_video

settings = Settings.from_env()
result = generate_video(
    settings,
    "从第一张图平滑过渡到第二张图，镜头缓慢推进，电影感",
    first_frame="first.png",
    last_frame="last.png",
    duration=10,
    ratio="16:9",
)
print("video:", result.video)
print("metadata:", result.directory / "metadata.json")

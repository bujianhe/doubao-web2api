from doubao_web2api import Settings, generate_image, generate_video

settings = Settings.from_env()

image = generate_image(settings, "一个简洁的黑白线稿：程序员坐在电脑前，白色背景")
print("image:", image.images)

video = generate_video(settings, "程序员深夜在办公室盯着电脑，屏幕光照在脸上", duration=10)
print("video:", video.video)

class Config(object):
    LOGGER = True

    # Get api_id & api_hash from my.telegram.org/apps
    OWNER_ID = "8635066797"
    sudo_users = ["8635066797"]
    GROUP_ID = "-100YOUR_GROUP_ID"
    TOKEN = "9133302589:AAE4zFFMwYqlW6_aWuuFT03J4J364WgpPzw"
    mongo_url = "mongodb+srv://Epic2:w85NP8dEHmQxA5s7@cluster0.tttvsf9.mongodb.net/?retryWrites=true&w=majority"
    PHOTO_URL = [
        "mongodb+srv://Epic2:w85NP8dEHmQxA5s7@cluster0.tttvsf9.mongodb.net/?retryWrites=true&w=majority",
        "https://telegra.ph//file/e64337bbc6cdac7e6b178.jpg", "https://telegra.ph/file/ed23556d07d33db18402d.jpg", "https://telegra.ph//file/32556c77847dff110577c.jpg", "https://telegra.ph//file/32556c77847dff110577c.jpg"]
    ]
    SUPPORT_CHAT = "Tom_Community1"
    UPDATE_CHAT = "Tom2k8CardChannel"
    BOT_USERNAME = "Tom2k8Card_BoT"
    CHARA_CHANNEL_ID = "-1004325257930"
    api_id = "20533795"
    api_hash = "f6cadf28523943f525e706e6ace8a250"


class Production(Config):
    LOGGER = True


class Development(Config):
    LOGGER = True
  

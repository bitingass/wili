-- Inherit the current game's translated speech instead of an outdated English copy.
-- Native talker:Say broadcasts the server's text unchanged to connected clients.
local function CopySpeech(source)
    local copy = {}
    for key, value in pairs(source) do
        copy[key] = type(value) == "table" and CopySpeech(value) or value
    end
    return copy
end

local speech = CopySpeech(STRINGS.CHARACTERS.GENERIC)
local language = LOC.GetLocaleCode()
local function LocalizedText(english, simplified, traditional)
    return language == "zht" and traditional or
               (language == "zh" or language == "zhr") and simplified or english
end

speech.ANNOUNCE_WILI_REVENGE = LocalizedText("Time To Revenge!", "反击的时候到了！", "反擊的時候到了！")
speech.ANNOUNCE_WILI_COUP_DE_GRACE = LocalizedText("Give you relief!", "给你一个解脱！", "給你一個解脫！")
speech.ANNOUNCE_WILI_NO_FOLLOWERS = LocalizedText("no follower I need", "我不需要追随者。", "我不需要追隨者。")
speech.ANNOUNCE_WILI_REJECTED = LocalizedText("get rejected", "它拒绝了我。", "它拒絕了我。")
speech.DESCRIBE.SCIMITAR = LocalizedText("Forbidden Twins", "禁忌的雙生", "禁忌的雙生")
speech.DESCRIBE.SCIMITAR_UPGRADED = LocalizedText(
    "Moonlight and shadow fused as one. Nothing beyond the rift can endure it.",
    "月辉与暗影彻底融为一体，噬尽一切异界之敌。",
    "月輝與暗影徹底融為一體，噬盡一切異界之敵。"
)
speech.ACTIONFAIL = speech.ACTIONFAIL or {}
speech.ACTIONFAIL.BUILD = speech.ACTIONFAIL.BUILD or {}
speech.ACTIONFAIL.BUILD.WILI_NEED_MAX_SHADOW_BATTLEAXE = LocalizedText(
    "The Shadow Maul must be at max level (Lv. 4) to upgrade the scimitar.",
    "暗影槌必须达到满级（4级）才能用来升级银月弯刀。",
    "暗影槌必須達到滿級（4級）才能用來升級銀月彎刀。"
)

return speech

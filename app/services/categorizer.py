from __future__ import annotations

import re
from typing import Iterable

# Keyword rules keyed by category slug.
# Strong matches (hashtags or explicit phrases) and normal keywords are checked
# case-insensitively across English and Russian Telegram captions/titles.
CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "cars": (
        "car", "cars", "supercar", "supercars", "hypercar", "jdm", "drift",
        "nissan", "gtr", "gt-r", "skyline", "supra", "toyota", "honda", "civic",
        "nsx", "subaru", "wrx", "sti", "mazda", "rx7", "rx-7", "miata", "bmw",
        "mercedes", "amg", "audi", "porsche", "ferrari", "lamborghini", "mclaren",
        "bugatti", "mustang", "corvette", "camaro", "challenger", "charger",
        "lexus", "mitsubishi", "evo", "lancer", "automotive", "motorsport",
        "auto", "vehicle", "sedan", "coupe", "roadster", "hatchback", "wheel",
        "тачка", "тачки", "авто", "машина", "машины", "дрифт", "бмв", "мерседес",
        "порше", "ниссан", "тойота", "ламборгини", "феррари", "супра", "гонка",
    ),
    "celebrities": (
        "celebrity", "celebrities", "actress", "actor", "singer", "popstar",
        "taylor swift", "taylorswift", "billie eilish", "billieeilish",
        "selena gomez", "ariana grande", "kylie jenner", "kendall jenner",
        "beyonce", "rihanna", "dua lipa", "zendaya", "scarlett johansson",
        "emma watson", "margot robbie", "jennifer lawrence", "angelina jolie",
        "brad pitt", "leonardo dicaprio", "tom holland", "keanu reeves",
        "hollywood", "red carpet", "grammy", "oscar", "met gala", "paparazzi",
        "знаменитость", "знаменитости", "актриса", "актер", "певица", "звезда",
    ),
    "cats": (
        "cat", "cats", "kitten", "kittens", "kitty", "kitties", "feline",
        "tabby", "siamese", "persian cat", "maine coon", "meow", "purr", "neko",
        "кот", "котик", "котики", "кошка", "кошки", "котенок", "котёнок", "котята", "мяу",
    ),
    "dogs": (
        "dog", "dogs", "puppy", "puppies", "pup", "doggo", "pupper", "canine",
        "golden retriever", "labrador", "husky", "corgi", "bulldog", "poodle",
        "beagle", "german shepherd", "rottweiler", "chihuahua", "shiba", "woof",
        "собака", "собаки", "щенок", "щенки", "пёс", "пес", "песик", "собачка",
    ),
    "birds": (
        "bird", "birds", "eagle", "owl", "parrot", "macaw", "cockatoo", "hawk",
        "falcon", "sparrow", "kingfisher", "toucan", "barbet", "courser", "robin",
        "hummingbird", "flamingo", "swan", "duck", "penguin", "peacock", "pigeon",
        "crow", "raven", "feather", "feathers", "avian", "ornithology", "plumage",
        "птица", "птицы", "птичка", "орел", "орёл", "сова", "попугай", "ястреб",
        "фламинго", "лебедь", "пингвин", "павлин", "воробей",
    ),
    "animals": (
        "animal", "animals", "wildlife", "wild life", "lion", "tiger", "wolf",
        "fox", "bear", "elephant", "giraffe", "zebra", "panda", "koala",
        "kangaroo", "monkey", "gorilla", "leopard", "cheetah", "jaguar", "panther",
        "deer", "stag", "moose", "rhino", "hippo", "crocodile", "snake", "turtle",
        "dolphin", "whale", "shark", "octopus", "butterfly", "butterflies", "insect",
        "squirrel", "rabbit", "bunny", "hedgehog", "mammal", "reptile", "safari",
        "животное", "животные", "зверь", "звери", "дикая природа", "лев", "тигр",
        "волк", "лиса", "медведь", "слон", "жираф", "панда", "олень", "дельфин",
        "кит", "акула", "бабочка", "бабочки", "кролик", "ежик", "ёжик",
    ),
    "anime": (
        "anime", "anime art", "anime_art", "manga", "otaku", "waifu", "chibi", "kawaii", "senpai",
        "naruto", "one piece", "attack on titan", "shingeki", "jujutsu kaisen",
        "demon slayer", "kimetsu", "my hero academia", "re:zero", "evangelion",
        "ghibli", "miyazaki", "genshin", "honkai", "vocaloid", "hatsune miku",
        "chainsaw man", "bleach", "dragon ball", "death note", "cowboy bebop",
        "аниме", "манга", "отаку", "тян", "наруто", "геншин", "гибли",
    ),
    "cartoons": (
        "cartoon", "cartoons", "toon", "disney", "pixar", "dreamworks",
        "nickelodeon", "cartoon network", "looney tunes", "spongebob", "simpsons",
        "futurama", "rick and morty", "adventure time", "gravity falls", "mickey",
        "tom and jerry", "scooby", "shrek", "toy story", "frozen", "comic",
        "мульт", "мультик", "мультфильм", "мультфильмы", "дисней", "пиксар",
    ),
    "nature": (
        "nature", "landscape", "mountain", "mountains", "forest", "woods",
        "waterfall", "ocean", "sea", "lake", "river", "valley", "canyon",
        "sunset", "sunrise", "dawn", "dusk", "sky", "clouds", "rainbow",
        "aurora", "northern lights", "beach", "coast", "desert", "glacier",
        "flower", "flowers", "rose", "roses", "tulip", "sakura", "blossom",
        "floral", "botanical", "tree", "trees", "autumn", "spring", "winter",
        "snow", "rain", "meadow", "earth", "volcano", "alps", "fjord",
        "природа", "пейзаж", "горы", "гора", "лес", "водопад", "океан", "море",
        "озеро", "река", "закат", "рассвет", "небо", "облака", "сияние",
        "пляж", "цветы", "цветок", "роза", "розы", "сакура", "деревья", "осень",
    ),
    "closeups": (
        "closeup", "close-up", "close up", "macro", "macrophotography", "micro",
        "detail", "details", "texture", "textures", "droplet", "droplets", "dew",
        "bokeh", "iris", "pupil", "eye macro", "water drop", "zoomed",
        "макро", "макросъемка", "крупный план", "детали", "текстура", "капля",
    ),
    "movies": (
        "movie", "movies", "cinema", "film", "films", "cinematography", "scene",
        "movie still", "film still", "screenplay", "director", "trailer", "box office",
        "imdb", "netflix", "marvel", "mcu", "dc comics", "star wars", "harry potter",
        "lord of the rings", "inception", "interstellar", "dune", "tarantino",
        "nolan", "kubrick", "scorsese", "actor on set", "behind the scenes",
        "кино", "фильм", "фильмы", "кинематограф", "кадр из фильма", "сериал",
        "съемки", "съёмки", "трейлер", "режиссер",
    ),
    "songs": (
        "song", "songs", "music", "musical", "concert", "live performance",
        "album", "single", "ep", "lyrics", "guitar", "piano", "violin", "drums",
        "band", "dj", "spotify", "soundcloud", "vinyl", "record", "melody",
        "rock", "hip hop", "hip-hop", "rap", "jazz", "pop music", "synth",
        "музыка", "песня", "песни", "концерт", "альбом", "гитара", "пианино",
        "трек", "клип", "группа",
    ),
    "gadgets": (
        "gadget", "gadgets", "tech", "technology", "smartphone", "iphone",
        "samsung", "pixel", "android", "ipad", "tablet", "laptop", "macbook",
        "notebook", "desktop", "pc setup", "battlestation", "keyboard", "mouse",
        "headphones", "earbuds", "airpods", "smartwatch", "apple watch",
        "camera", "lens", "dslr", "mirrorless", "drone", "console", "playstation",
        "ps5", "xbox", "nintendo", "gpu", "cpu", "hardware", "robot", "vr",
        "гаджет", "гаджеты", "техника", "технологии", "смартфон", "айфон",
        "ноутбук", "компьютер", "клавиатура", "наушники", "камера", "дрон",
    ),
    "biology": (
        "biology", "biological", "cell", "cells", "dna", "rna", "gene", "genes",
        "genetics", "genome", "neuron", "neurons", "brain", "anatomy", "organ",
        "microscope", "microscopic", "bacteria", "virus", "fungi", "mushroom",
        "fungus", "molecule", "protein", "mitochondria", "organism", "species",
        "evolution", "marine biology", "coral", "biochemistry", "science",
        "биология", "клетка", "клетки", "днк", "нейрон", "анатомия", "микроскоп",
        "бактерии", "вирус", "гриб", "грибы", "молекула", "наука",
    ),
    "sports": (
        "sport", "sports", "football", "soccer", "basketball", "nba", "nfl",
        "fifa", "uefa", "champions league", "premier league", "tennis", "baseball",
        "hockey", "nhl", "ufc", "mma", "boxing", "f1", "formula 1", "motogp",
        "cycling", "swimming", "gym", "fitness", "workout", "marathon", "running",
        "olympic", "olympics", "athlete", "stadium", "championship", "goal",
        "спорт", "футбол", "баскетбол", "хоккей", "теннис", "бокс", "фитнес",
        "тренировка", "олимпиада", "стадион", "матч", "гол",
    ),
    "food": (
        "food", "foodporn", "foodie", "recipe", "recipes", "cooking", "cook",
        "chef", "kitchen", "meal", "breakfast", "lunch", "dinner", "brunch",
        "dessert", "cake", "cupcake", "chocolate", "ice cream", "coffee",
        "espresso", "latte", "tea", "pizza", "burger", "pasta", "steak",
        "sushi", "ramen", "salad", "soup", "bread", "bakery", "pastry",
        "fruit", "berry", "restaurant", "delicious", "yummy", "tasty",
        "еда", "рецепт", "рецепты", "готовка", "кухня", "завтрак", "обед",
        "ужин", "десерт", "торт", "шоколад", "кофе", "пицца", "бургер",
        "суши", "паста", "салат", "суп", "выпечка", "вкусно",
    ),
    "travel": (
        "travel", "travelgram", "trip", "vacation", "holiday", "tour", "tourism",
        "tourist", "wanderlust", "explore", "adventure", "destination",
        "airport", "flight", "airplane", "hotel", "resort", "cruise",
        "europe", "asia", "paris", "london", "rome", "venice", "italy", "spain",
        "switzerland", "norway", "iceland", "japan", "tokyo", "kyoto", "dubai",
        "new york", "bali", "thailand", "greece", "santorini", "montana", "alaska",
        "путешествие", "путешествия", "туризм", "отпуск", "поездка", "перелет",
        "аэропорт", "отель", "город", "улица", "остров", "альпы", "париж", "италия",
    ),
    "architecture": (
        "architecture", "architectural", "building", "buildings", "skyscraper",
        "tower", "cathedral", "church", "temple", "palace", "castle", "bridge",
        "interior", "facade", "modernism", "brutalism", "gothic", "baroque",
        "minimalist home", "villa", "mansion", "apartment", "urban design",
        "архитектура", "здание", "здания", "небоскреб", "башня", "собор",
        "дворец", "замок", "мост", "интерьер", "фасад",
    ),
    "art": (
        "art", "artwork", "painting", "oil painting", "watercolor", "acrylic",
        "sketch", "drawing", "illustration", "digital art", "concept art",
        "sculpture", "statue", "canvas", "museum", "gallery", "portrait",
        "surrealism", "impressionism", "abstract", "graffiti", "mural",
        "искусство", "арт", "картина", "живопись", "акварель", "рисунок",
        "скетч", "иллюстрация", "скульптура", "музей", "портрет", "граффити",
    ),
    "adult": (
        "nsfw", "18+", "adult", "erotic", "boudoir", "lingerie", "bikini model",
        "glamour", "pinup", "pin-up", "onlyfans", "sensual",
    ),
}

# Channels whose feed mixes many topics (e.g. generic wallpaper/daily pic channels).
# For these channels, caption/hashtag matches sort photos into specific categories
# before falling back to the channel's default category.
MIXED_CHANNEL_HINTS = (
    "wallpaper", "wallpapers", "4k", "8k", "hd_pics", "pics", "photos",
    "images", "daily", "aesthetic", "pinterest", "random", "mix",
)

_WORD_SPLIT_RE = re.compile(r"[^\w\+#-]+", re.UNICODE)


def _is_mixed_channel(username: str | None, title: str | None) -> bool:
    hay = f"{username or ''} {title or ''}".lower()
    # Dedicated car/anime wallpaper channels should NOT be treated as generic mixed channels
    if any(
        spec in hay
        for spec in (
            "jdm", "car", "anime", "cartoon", "disney", "cat", "dog", "bird",
            "sport", "food", "movie", "taylor", "billie", "macro", "micro",
            "wildlife", "animal", "biology", "botany", "album", "cover",
            "gadget", "iphone", "paint", "travel", "cities",
        )
    ):
        return False
    return any(hint in hay for hint in MIXED_CHANNEL_HINTS)


SPAM_SHORTLINK_DOMAINS = (
    "vk.com/album",
    "vk.cc/",
    "vk.me/",
    "clck.ru/",
    "bit.ly/",
    "tinyurl.com/",
)

SPAM_AD_PATTERNS = (
    "арт.",
    "закажи сейчас",
    "плати при получении",
    "скидки до",
    "реклама",
    "жилой комплекс",
    "лотерею green card",
    "вирус коксаки",
    "подробнее на сайте",
    "купить можно",
    "оформить заказ",
    "promo code",
    "use code",
    "sponsored",
)


def is_spam_or_ad(title: str | None, description: str | None = None) -> bool:
    """Detect promotional ads, affiliate-redirect posts, and hijacked shop spam."""
    text = f"{title or ''} {description or ''}".lower()
    if not text.strip():
        return False
    if any(dom in text for dom in SPAM_SHORTLINK_DOMAINS):
        return True
    return any(pattern in text for pattern in SPAM_AD_PATTERNS)


def _score_text(
    text: str,
    categories: Iterable[tuple[int, str, str] | tuple[int, str, str, str | None]],
) -> list[tuple[int, int]]:
    """Return [(category_id, score), ...] sorted descending by score."""
    if not text or not text.strip():
        return []

    lowered = text.lower()
    hashtags = set(re.findall(r"#([\w-]+)", lowered))
    tokens = set(_WORD_SPLIT_RE.split(lowered))

    scores: list[tuple[int, int]] = []
    for cat in categories:
        cat_id, name, slug = cat[0], cat[1], cat[2]
        desc = cat[3] if len(cat) > 3 else None

        keywords = list(CATEGORY_KEYWORDS.get(slug, ()))
        # Include category's own name/slug and any user-configured keywords from description
        for extra in (name.lower(), slug.lower().replace("-", " ")):
            if extra and extra not in keywords:
                keywords.append(extra)
        if desc:
            for part in re.split(r"[,;\n]+", desc.lower()):
                kw = part.strip()
                if kw and len(kw) >= 2 and kw not in keywords:
                    keywords.append(kw)

        score = 0
        for kw in keywords:
            if not kw:
                continue
            kw_slug = kw.replace(" ", "")
            if kw in hashtags or kw_slug in hashtags:
                score += 4
            elif " " in kw or "-" in kw or "+" in kw:
                if kw in lowered:
                    score += 3
            elif kw in tokens:
                score += 2
            elif len(kw) >= 5 and any(tok.startswith(kw) for tok in tokens if len(tok) >= len(kw)):
                score += 1

        if score > 0:
            scores.append((cat_id, score))

    scores.sort(key=lambda pair: pair[1], reverse=True)
    return scores


def classify_channel(
    username: str | None,
    title: str | None,
    description: str | None,
    categories: Iterable[tuple[int, str, str]],
) -> int | None:
    """Infer the best category_id for a Telegram channel from its metadata."""
    combined = " ".join(
        part for part in (
            (username or "").replace("_", " "),
            title or "",
            description or "",
        )
        if part
    )
    scores = _score_text(combined, categories)
    return scores[0][0] if scores else None


def classify_media(
    title: str | None,
    description: str | None,
    channel_category_id: int | None,
    channel_username: str | None,
    channel_title: str | None,
    categories: Iterable[tuple[int, str, str]],
    force_content_sort: bool = False,
) -> int | None:
    """Sort an imported Telegram image into a category.

    Rules:
    - Ignore boilerplate titles like 'From @channel'.
    - If the channel has no assigned category, or is a mixed/general channel
      (e.g. @Wallpapers), or `force_content_sort` is enabled, classify by
      caption/hashtag keywords first and fall back to channel_category_id.
    - For dedicated single-topic channels (e.g. @jdm_wallpaper, @cute_cats),
      preserve `channel_category_id` unless overridden by overwhelming caption signal.
    """
    categories = list(categories)
    if any(cat[0] == channel_category_id and cat[2] == "adult" for cat in categories):
        return channel_category_id

    clean_title = (title or "").strip()
    if clean_title.lower().startswith("from @"):
        clean_title = ""

    text = " ".join(p for p in (clean_title, (description or "").strip()) if p)
    scores = _score_text(text, categories)

    mixed = _is_mixed_channel(channel_username, channel_title)

    if channel_category_id is None:
        if scores:
            return scores[0][0]
        return classify_channel(channel_username, channel_title, None, categories)

    if mixed or force_content_sort:
        if scores and scores[0][1] >= 2:
            return scores[0][0]
        return channel_category_id

    # Dedicated channel: trust channel's category unless an unmistakable hashtag/multi-keyword hit says otherwise
    if scores and scores[0][0] != channel_category_id and scores[0][1] >= 6:
        return scores[0][0]

    return channel_category_id

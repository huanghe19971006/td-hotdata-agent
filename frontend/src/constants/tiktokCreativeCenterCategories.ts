export const TIKTOK_CREATIVE_CENTER_CATEGORY_PREFIX = "tiktok_category:" as const;

export const TIKTOK_CREATIVE_CENTER_CATEGORIES = [
  { value: `${TIKTOK_CREATIVE_CENTER_CATEGORY_PREFIX}all`, label: "全部" },
  { value: `${TIKTOK_CREATIVE_CENTER_CATEGORY_PREFIX}education`, label: "教育" },
  { value: `${TIKTOK_CREATIVE_CENTER_CATEGORY_PREFIX}vehicle_transportation`, label: "汽车与交通" },
  { value: `${TIKTOK_CREATIVE_CENTER_CATEGORY_PREFIX}baby_kids_maternity`, label: "母婴与儿童" },
  { value: `${TIKTOK_CREATIVE_CENTER_CATEGORY_PREFIX}beauty_personal_care`, label: "美妆与个护" },
  { value: `${TIKTOK_CREATIVE_CENTER_CATEGORY_PREFIX}tech_electronics`, label: "科技与电子" },
  { value: `${TIKTOK_CREATIVE_CENTER_CATEGORY_PREFIX}travel`, label: "旅游" },
  { value: `${TIKTOK_CREATIVE_CENTER_CATEGORY_PREFIX}household_products`, label: "家居日用" },
  { value: `${TIKTOK_CREATIVE_CENTER_CATEGORY_PREFIX}pets`, label: "宠物" },
  { value: `${TIKTOK_CREATIVE_CENTER_CATEGORY_PREFIX}home_improvement`, label: "家装家居" },
  { value: `${TIKTOK_CREATIVE_CENTER_CATEGORY_PREFIX}apparel_accessories`, label: "服饰与配饰" },
  { value: `${TIKTOK_CREATIVE_CENTER_CATEGORY_PREFIX}news_entertainment`, label: "新闻与娱乐" },
  { value: `${TIKTOK_CREATIVE_CENTER_CATEGORY_PREFIX}games`, label: "游戏" },
  { value: `${TIKTOK_CREATIVE_CENTER_CATEGORY_PREFIX}food_beverage`, label: "食品与饮料" },
  { value: `${TIKTOK_CREATIVE_CENTER_CATEGORY_PREFIX}sports_outdoor`, label: "运动与户外" },
  { value: `${TIKTOK_CREATIVE_CENTER_CATEGORY_PREFIX}health`, label: "健康" },
] as const;

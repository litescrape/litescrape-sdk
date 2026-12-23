# litescrape-sdk

Python SDK for the [Litescrape API](https://litescrape.com): validated, concurrent, retrying calls to all
671 endpoints, covering search engines (Google, Bing, Brave, DuckDuckGo, Yahoo, Yandex, Baidu, Naver), AI
answers (Google AI Mode and Gemini, Bing and Brave AI Mode, ChatGPT), maps and reviews, app stores,
social platforms (YouTube, TikTok, Instagram, Facebook, X, LinkedIn, Reddit), retail, jobs, real estate,
travel, code and research (GitHub, Hugging Face, arXiv, OpenAlex), and web pages, with results returned
in input order. The [endpoint table](#endpoints) lists every request class.

```
pip install litescrape-sdk
```

```python
import os
from litescrape_sdk import GoogleMaps, scrape

os.environ["LITESCRAPE_API_KEY"] = "ls_live_..."

results = scrape(
    [
        {"endpoint": "google_search", "q": "coffee grinders", "gl": "us"},
        GoogleMaps(q="coffee", type="search", ll="@40.745,-73.988,14z"),
    ]
)
for result in results:
    print(result.ok, result.data or result.error)
```

`help(litescrape_sdk.scrape)` documents every argument, the retry and concurrency rules, and the error
types. `ascrape` is the same function for asyncio code, and `litescrape_sdk.REQUEST_TYPES` maps each
`endpoint` slug to its request class.

Most endpoints are sent as `GET` with query parameters. Those that take arrays or nested objects, such as
`WebFetch`, `GoogleShoppingMerchantUrls`, `BookingSearch`, and `ChatGPTChatCompletions`, are sent as a JSON
`POST` body instead. Each class's `method` says which, and `body()` shows the JSON it sends. Array
parameters on the job and real estate searches (`LevelsSearch(companies=[...])`,
`ZillowSearch(property_types=[...])`, ...) are JSON-encoded in the query for you.

Parameters keep the API's names, with two exceptions in Python: eBay's underscore parameters are fields
without the underscore (`EbaySearch(nkw="lego", ipg=25)` sends `_nkw` and `_ipg`), and the `path` parameter
of `HuggingFaceFiles` is the field `path_`. Dictionaries accept the API's own spelling.

Types, required parameters, choices, and bounds are checked before anything is sent. Rules the SDK does not
check, such as the exact form of an ID or which parameters go together on newer endpoints, are left to the
API, which answers 400 `invalid_request` with details and does not bill the call.

Development: `uv sync`, then `uv run pytest`, `uv run ruff check .`, and `uv run ruff format .`. To pick up
API changes, run `uv run python scripts/update_endpoints.py https://api.litescrape.com/api/openapi.json`,
which rewrites the generated request classes, the test contract, and the table below; `uv run pytest` then
names any parameter to adjust in the hand-written `models.py`.

## Durable batches and recovery

Requires an API deployment with durable batch support. Set `batched=True` to submit every query
before polling for completion. The server continues processing accepted jobs if your computer
disconnects or the Python process exits. Responses are retained for 24 hours after completion.

```python
from litescrape_sdk import GoogleSearch, scrape

queries = [GoogleSearch(q="coffee grinders"), GoogleSearch(q="espresso machines")]
results = scrape(queries, batched=True, cache_path="./my-batch.sqlite3")

# After a crash or disconnect, rerun with the same inputs, key and cache path:
results = scrape(queries, batched=True, useCache=True, cache_path="./my-batch.sqlite3")
for result in results:
    print(result.job_id, result.data or result.error)
```

The SDK saves the entire workload's submission intentions and batch IDs before sending its first
request, then saves returned job IDs. The server provisions dedicated batch workers from accepted
inputs and assigns work as matching identities become ready. `useCache=False`
is the default and creates fresh jobs. `useCache=True` retrieves matching saved jobs; it creates
replacements only when the server confirms a job is missing or expired. A polling outage does
not trigger a fresh charge. Reordering distinct queries preserves their cache matches; identical
queries are matched by occurrence. Keep separate cache files for independently resumable batches.
The default path is `~/.cache/litescrape/jobs.sqlite3`, configurable with `LITESCRAPE_JOB_CACHE`.
The cache stores batch IDs, job IDs and request fingerprints, without raw API keys or query text.

New jobs reserve one credit; terminal failures refund that reservation. Polling and retrying the
same submission do not consume more credits. Batch mode skips the synchronous whole-list balance
check so previously paid results can be recovered even with no credits remaining. Check every
`Result` for submission errors, including insufficient credits for new jobs.

`concurrency` controls simultaneous submission/poll requests (default 32); execution uses separate
server batch capacity. Network retries and polling use exponential backoff with jitter, capped at
30 seconds; retries honor `Retry-After`. All results are returned in input order. `ascrape` accepts
the same options. A server `request_timeout` applies to each worker attempt after queueing.

## Google Search fast mode

Google Search supports `GoogleSearch(q="coffee grinders", fast_mode=True)` to
return only organic results plus search metadata and parameters. This skips
AI Overview and other result groups. The default is the full response; fast mode
is unavailable on the dedicated AI Overview endpoint. Requires an API deployment
that supports `fast_mode`.

`num` on `GoogleSearch` and `GoogleAiOverview` accepts 1 to 10, the most Google returns on one
page; `pages=3` combines up to three pages in one call. To page further, send
`GoogleSearch(page_token=...)` alone with the `pagination.next_page_token`
from the previous response, within five minutes; `start` also still works.

## Fetch and screenshots

`WebFetch` renders a public web page and returns it as Markdown, HTML, or plain text;
`WebScreenshot` returns a PNG screenshot encoded as base64. Both are sent as a JSON body, so list
selectors, cookies, scripts, and a `Viewport` work directly.

```python
import base64

from litescrape_sdk import WebFetch, WebScreenshot, scrape

page, shot = scrape(
    [
        WebFetch(url="https://example.com", respond_with="markdown", target_selector=["article", "main"]),
        WebScreenshot(url="https://example.com", full_page=True, viewport={"width": 1440, "height": 900}),
    ]
)
page = page.raise_for_error()
print(page["title"], page["url"])
print(page["content"])
png = base64.b64decode(shot.raise_for_error()["screenshot_base64"])
```

A rendered error page is still a successful, billed capture unless you set `assert_status_code`
(for example `200`); a different origin status is then rejected without billing. `respond_with` is
`content` (the default), `markdown`, `html`, `text`, `frontmatter`, or a `+` combination such as
`markdown+frontmatter`. Screenshots moved from `respond_with="screenshot"` to `WebScreenshot`.
The 0.6 options `wait_until`, `with_links`, and `with_images` are replaced by `respond_timing`,
`retain_links`, and `retain_images`.

## ChatGPT and merchant URLs

```python
from litescrape_sdk import ChatGPTChatCompletions, GoogleShoppingMerchantUrls, scrape

results = scrape(
    [
        ChatGPTChatCompletions(messages=[{"role": "user", "content": "What is the tallest building?"}]),
        GoogleShoppingMerchantUrls(
            products=[{"headline_offer_docid": "5148952067814683768", "merchant": "Target"}]
        ),
    ]
)
answer = results[0].raise_for_error()
print(answer["choices"][0]["message"]["content"])
```

Each ChatGPT call starts a fresh conversation; resend earlier messages for context. The last message
must have role `user`. Merchant URL lookups take 1 to 100 headline offers copied from a
`GoogleShopping` result.

## Request deadlines

Set `request_timeout` on `scrape` or `ascrape` to apply a server deadline to every item.
Set `timeout` on an individual request to override that default. Both accept seconds greater than
0 and at most 180, including fractional seconds; the API caps synchronous calls at 100, which is also its
default.

```python
from litescrape_sdk import GoogleSearch, RequestDeadlineExceededError, scrape

(result,) = scrape(
    [GoogleSearch(q="coffee grinders")],
    request_timeout=15,
    attempts=1,
)
if isinstance(result.error, RequestDeadlineExceededError):
    print(result.error.request_id, result.error.retryable, result.error.message)
else:
    print(result.raise_for_error())

# A per-item deadline also works in dictionaries.
results = scrape(
    [
        GoogleSearch(q="coffee", timeout=10),
        {"endpoint": "google_search", "q": "tea", "timeout": 20},
    ],
    attempts=1,
)
```

The deadline covers the entire API request from gateway receipt, including admission, scraping,
and billing. On expiry, the API returns HTTP 503 with the new `request_deadline_exceeded` code,
`retryable: true`, a request ID, and a description. That attempt is not charged. The API cancels
the underlying scrape to release concurrency; credit and concurrency cleanup can finish shortly
after the response.

The SDK retries this response using its usual `attempts` and `Retry-After` rules. Each attempt gets
its own deadline; use `attempts=1` as above to receive the first timeout immediately. SDK queueing,
the status check, network transit, retry waits, and the full batch are outside the server deadline.

The existing `scrape(..., timeout=120)` argument remains the HTTP transport timeout. Keep it longer
than the server deadline so the API can return its error. A client-side `TransportError` alone does
not guarantee that the request was unbilled.

## Store APIs

The nine Google Play and Apple App Store operations (`GooglePlayApps` through
`AppleAppStoreReviews` in the [endpoint table](#endpoints)) use your existing key. Fields depend on
what the storefront supplies.

```python
from litescrape_sdk import GooglePlayApps, GooglePlayProduct, AppleAppStoreSearch, scrape

results = scrape(
    [
        GooglePlayApps(q="coffee", hl="en", gl="us"),
        GooglePlayProduct(product_id="com.duolingo"),
        AppleAppStoreSearch(term="coffee", country="us", num=10),
    ]
)
for result in results:
    print(result.raise_for_error())
```

Follow `litescrape_pagination.next` or use the returned continuation with the same operation
and parameters. Each successful page consumes one call; failures do not. For Google Play,
`chart`, `next_page_token`, `section_page_token`, and `see_more_token` are mutually exclusive.
Queries exclude category filters and charts. Search text is limited to 2,048 UTF-8 bytes,
so non-ASCII characters can consume more than one byte. Apple search also limits
URL-encoded terms to 4,096 bytes. Apps/games charts require
`store_device="phone"` or an omitted device; other device storefronts are browsable without a chart. Omit `store_device` when using an apps or games query or category.
`GooglePlayGames(q=...)` uses the shared Android app search; omit `q` or choose `games_category`
to browse games. Apple review pages
are one-based; exhausted pages return an empty list. Mac reviews use newest-first ordering.

`search_metadata.raw_file` and `prettify_file`, when returned, link to authenticated response
artifacts retained for at least seven days (today and the previous seven UTC date buckets). Download them with the same bearer key; downloads are unbilled.
Apple search applies category and case-insensitive developer-name filters before the `num` ceiling.
The native search window can contain fewer matching results than that ceiling.
See the [API reference](https://litescrape.com/docs) for every parameter and response group.

## Endpoints

`AmazonFeaturedReviews`, `AmazonMediaReviews`, `CopilotChatCompletions`, `TikTokSearchKeyword`, and
`TikTokSearchTop` are still importable, but the API has retired them and answers 410 `endpoint_deprecated`.

<!-- endpoints -->
| Request class | Endpoint slug | Route |
| --- | --- | --- |
| `Alibaba1688Product` | `1688_product` | `GET /api/1688/product` |
| `Alibaba1688Search` | `1688_search` | `GET /api/1688/search` |
| `AgodaRates` | `agoda_rates` | `GET /api/agoda/rates` |
| `AirbnbSearch` | `airbnb_search` | `GET /api/airbnb/search` |
| `AlcampoProduct` | `alcampo_product` | `GET /api/alcampo/product` |
| `AlcampoSearch` | `alcampo_search` | `GET /api/alcampo/search` |
| `AlibabaSearch` | `alibaba_search` | `GET /api/alibaba/search` |
| `AliExpressProduct` | `aliexpress_product` | `POST /api/aliexpress/product` |
| `AliExpressReviews` | `aliexpress_reviews` | `GET /api/aliexpress/reviews` |
| `AliExpressSearch` | `aliexpress_search` | `GET /api/aliexpress/search` |
| `AliExpressStore` | `aliexpress_store` | `GET /api/aliexpress/store` |
| `AllegroProduct` | `allegro_product` | `GET /api/allegro/product` |
| `AllegroSearch` | `allegro_search` | `GET /api/allegro/search` |
| `AllkeyshopProduct` | `allkeyshop_product` | `GET /api/allkeyshop/product` |
| `AllkeyshopSearch` | `allkeyshop_search` | `GET /api/allkeyshop/search` |
| `AlternateProduct` | `alternate_product` | `GET /api/alternate/product` |
| `AlternateSearch` | `alternate_search` | `GET /api/alternate/search` |
| `AmazonAutocomplete` | `amazon_autocomplete` | `GET /api/amazon/autocomplete` |
| `AmazonBestsellers` | `amazon_bestsellers` | `GET /api/amazon/bestsellers` |
| `AmazonCategories` | `amazon_categories` | `GET /api/amazon/categories` |
| `AmazonDeals` | `amazon_deals` | `GET /api/amazon/deals` |
| `AmazonOffers` | `amazon_offers` | `GET /api/amazon/offers` |
| `AmazonProduct` | `amazon_product` | `GET /api/amazon/product` |
| `AmazonSearch` | `amazon_search` | `GET /api/amazon/search` |
| `AmazonSeller` | `amazon_seller` | `GET /api/amazon/seller` |
| `AmazonSellerProducts` | `amazon_seller_products` | `GET /api/amazon/seller-products` |
| `AmazonSellerReviews` | `amazon_seller_reviews` | `GET /api/amazon/seller-reviews` |
| `AmazonShop` | `amazon_shop` | `GET /api/amazon/shop` |
| `ApartmentsProperty` | `apartments_property` | `GET /api/apartments/property` |
| `ApartmentsSearch` | `apartments_search` | `GET /api/apartments/search` |
| `AppleAppStoreProduct` | `apple_app_store_product` | `GET /api/apple/app-store/product` |
| `AppleAppStoreReviews` | `apple_app_store_reviews` | `GET /api/apple/app-store/reviews` |
| `AppleAppStoreSearch` | `apple_app_store_search` | `GET /api/apple/app-store/search` |
| `AppleMapsPlaces` | `apple_maps_places` | `GET /api/apple/maps/places` |
| `AppleMapsReviews` | `apple_maps_reviews` | `GET /api/apple/maps/reviews` |
| `AppleMusicAlbum` | `apple_music_album` | `GET /api/apple-music/album` |
| `AppleMusicArtist` | `apple_music_artist` | `GET /api/apple-music/artist` |
| `AppleMusicSearch` | `apple_music_search` | `GET /api/apple-music/search` |
| `AppleMusicTrack` | `apple_music_track` | `GET /api/apple-music/track` |
| `ArgosProduct` | `argos_product` | `GET /api/argos/product` |
| `ArgosSearch` | `argos_search` | `GET /api/argos/search` |
| `ArxivAnnouncements` | `arxiv_announcements` | `GET /api/arxiv/announcements` |
| `ArxivAuthor` | `arxiv_author` | `GET /api/arxiv/author` |
| `ArxivBibtex` | `arxiv_bibtex` | `GET /api/arxiv/bibtex` |
| `ArxivCategories` | `arxiv_categories` | `GET /api/arxiv/categories` |
| `ArxivCategory` | `arxiv_category` | `GET /api/arxiv/category` |
| `ArxivFieldSearch` | `arxiv_field_search` | `GET /api/arxiv/field-search` |
| `ArxivJournal` | `arxiv_journal` | `GET /api/arxiv/journal` |
| `ArxivMonthly` | `arxiv_monthly` | `GET /api/arxiv/monthly` |
| `ArxivPaper` | `arxiv_paper` | `GET /api/arxiv/paper` |
| `ArxivPapers` | `arxiv_papers` | `GET /api/arxiv/papers` |
| `ArxivRecent` | `arxiv_recent` | `GET /api/arxiv/recent` |
| `ArxivSearch` | `arxiv_search` | `GET /api/arxiv/search` |
| `ArxivSubmissions` | `arxiv_submissions` | `GET /api/arxiv/submissions` |
| `ArxivVersions` | `arxiv_versions` | `GET /api/arxiv/versions` |
| `AshbySearch` | `ashby_search` | `GET /api/ashby/search` |
| `AsosProduct` | `asos_product` | `GET /api/asos/product` |
| `AsosSearch` | `asos_search` | `GET /api/asos/search` |
| `AtidaProduct` | `atida_product` | `GET /api/atida/product` |
| `AtidaSearch` | `atida_search` | `GET /api/atida/search` |
| `BaiduSearch` | `baidu_search` | `GET /api/baidu/search` |
| `BestBuyProduct` | `bestbuy_product` | `GET /api/bestbuy/product` |
| `BestBuyReviews` | `bestbuy_reviews` | `GET /api/bestbuy/reviews` |
| `BestBuySearch` | `bestbuy_search` | `GET /api/bestbuy/search` |
| `BilibiliCommentReplies` | `bilibili_comment_replies` | `GET /api/bilibili/comment-replies` |
| `BilibiliComments` | `bilibili_comments` | `GET /api/bilibili/comments` |
| `BilibiliLiveRoom` | `bilibili_live_room` | `GET /api/bilibili/live-room` |
| `BilibiliPopular` | `bilibili_popular` | `GET /api/bilibili/popular` |
| `BilibiliProfile` | `bilibili_profile` | `GET /api/bilibili/profile` |
| `BilibiliProfileVideos` | `bilibili_profile_videos` | `GET /api/bilibili/profile-videos` |
| `BilibiliSearch` | `bilibili_search` | `GET /api/bilibili/search` |
| `BilibiliUserVideos` | `bilibili_user_videos` | `GET /api/bilibili/user-videos` |
| `BilibiliVideo` | `bilibili_video` | `GET /api/bilibili/video` |
| `BilibiliVideoComments` | `bilibili_video_comments` | `GET /api/bilibili/video-comments` |
| `BingAiMode` | `bing_ai_mode` | `GET /api/bing/ai-mode` |
| `BingAutocomplete` | `bing_autocomplete` | `GET /api/bing/autocomplete` |
| `BingImages` | `bing_images` | `GET /api/bing/images` |
| `BingMaps` | `bing_maps` | `GET /api/bing/maps` |
| `BingProduct` | `bing_product` | `GET /api/bing/product` |
| `BingSearch` | `bing_search` | `GET /api/bing/search` |
| `BingShopping` | `bing_shopping` | `GET /api/bing/shopping` |
| `BlueskyFeedPosts` | `bluesky_feed_posts` | `GET /api/bluesky/feed-posts` |
| `BlueskyFollowers` | `bluesky_followers` | `GET /api/bluesky/followers` |
| `BlueskyFollowing` | `bluesky_following` | `GET /api/bluesky/following` |
| `BlueskyPost` | `bluesky_post` | `GET /api/bluesky/post` |
| `BlueskyPostLikes` | `bluesky_post_likes` | `GET /api/bluesky/post-likes` |
| `BlueskyPostQuotes` | `bluesky_post_quotes` | `GET /api/bluesky/post-quotes` |
| `BlueskyPostReposts` | `bluesky_post_reposts` | `GET /api/bluesky/post-reposts` |
| `BlueskyPosts` | `bluesky_posts` | `GET /api/bluesky/posts` |
| `BlueskyProfile` | `bluesky_profile` | `GET /api/bluesky/profile` |
| `BlueskySearch` | `bluesky_search` | `GET /api/bluesky/search` |
| `BlueskySearchUsers` | `bluesky_search_users` | `GET /api/bluesky/search-users` |
| `BolProduct` | `bol_product` | `GET /api/bol/product` |
| `BolSearch` | `bol_search` | `GET /api/bol/search` |
| `BookingDetail` | `booking_detail` | `GET /api/booking/detail` |
| `BookingRooms` | `booking_rooms` | `GET /api/booking/rooms` |
| `BookingSearch` | `booking_search` | `POST /api/booking/search` |
| `BraveAiMode` | `brave_ai_mode` | `GET /api/brave/ai-mode` |
| `BraveSearch` | `brave_search` | `GET /api/brave/search` |
| `CardsGradedCert` | `cards_graded_cert` | `GET /api/cards/graded-cert` |
| `CardsPopulation` | `cards_population` | `GET /api/cards/population` |
| `CardsPopulationSearch` | `cards_population_search` | `GET /api/cards/population-search` |
| `CarrefourProduct` | `carrefour_product` | `GET /api/carrefour/product` |
| `CarrefourSearch` | `carrefour_search` | `GET /api/carrefour/search` |
| `CasaDelLibroProduct` | `casadellibro_product` | `GET /api/casadellibro/product` |
| `CasaDelLibroSearch` | `casadellibro_search` | `GET /api/casadellibro/search` |
| `CdiscountProduct` | `cdiscount_product` | `GET /api/cdiscount/product` |
| `CdiscountSearch` | `cdiscount_search` | `GET /api/cdiscount/search` |
| `CdonProduct` | `cdon_product` | `GET /api/cdon/product` |
| `CdonSearch` | `cdon_search` | `GET /api/cdon/search` |
| `ChatGPTChatCompletions` | `chatgpt_chat_completions` | `POST /api/chatgpt/chat/completions` |
| `CoinMarketCapListings` | `coinmarketcap_listings` | `GET /api/coinmarketcap/listings` |
| `ContinenteProduct` | `continente_product` | `GET /api/continente/product` |
| `ContinenteSearch` | `continente_search` | `GET /api/continente/search` |
| `CoolmodProduct` | `coolmod_product` | `GET /api/coolmod/product` |
| `CoolmodSearch` | `coolmod_search` | `GET /api/coolmod/search` |
| `CraigslistAreas` | `craigslist_areas` | `GET /api/craigslist/areas` |
| `CraigslistCategories` | `craigslist_categories` | `GET /api/craigslist/categories` |
| `CraigslistPosting` | `craigslist_posting` | `GET /api/craigslist/posting` |
| `CraigslistSearch` | `craigslist_search` | `GET /api/craigslist/search` |
| `CraigslistSearchSuggestions` | `craigslist_search_suggestions` | `GET /api/craigslist/search-suggestions` |
| `CrossrefReferences` | `crossref_references` | `GET /api/crossref/references` |
| `CrossrefSearch` | `crossref_search` | `GET /api/crossref/search` |
| `CrossrefWork` | `crossref_work` | `GET /api/crossref/work` |
| `DoubanComments` | `douban_comments` | `GET /api/douban/comments` |
| `DoubanGroupTopic` | `douban_group_topic` | `GET /api/douban/group-topic` |
| `DoubanReviews` | `douban_reviews` | `GET /api/douban/reviews` |
| `DoubanSearch` | `douban_search` | `GET /api/douban/search` |
| `DouyinHashtag` | `douyin_hashtag` | `GET /api/douyin/hashtag` |
| `DouyinHashtagVideos` | `douyin_hashtag_videos` | `GET /api/douyin/hashtag-videos` |
| `DouyinProfile` | `douyin_profile` | `GET /api/douyin/profile` |
| `DouyinProfileVideos` | `douyin_profile_videos` | `GET /api/douyin/profile-videos` |
| `DouyinSong` | `douyin_song` | `GET /api/douyin/song` |
| `DouyinTrendingSearches` | `douyin_trending_searches` | `GET /api/douyin/trending-searches` |
| `DouyinTrendingVideos` | `douyin_trending_videos` | `GET /api/douyin/trending-videos` |
| `DouyinVideo` | `douyin_video` | `GET /api/douyin/video` |
| `DouyinVideoComments` | `douyin_video_comments` | `GET /api/douyin/video-comments` |
| `DuckDuckGoMaps` | `duckduckgo_maps` | `GET /api/duckduckgo/maps` |
| `DuckDuckGoSearch` | `duckduckgo_search` | `GET /api/duckduckgo/search` |
| `EbayDescription` | `ebay_description` | `GET /api/ebay/description` |
| `EbayProduct` | `ebay_product` | `GET /api/ebay/product` |
| `EbayProductReviews` | `ebay_product_reviews` | `GET /api/ebay/product-reviews` |
| `EbaySearch` | `ebay_search` | `GET /api/ebay/search` |
| `EbaySeller` | `ebay_seller` | `GET /api/ebay/seller` |
| `EbaySellerFeedback` | `ebay_seller_feedback` | `GET /api/ebay/seller-feedback` |
| `ElCorteInglesProduct` | `elcorteingles_product` | `GET /api/elcorteingles/product` |
| `ElCorteInglesSearch` | `elcorteingles_search` | `GET /api/elcorteingles/search` |
| `EpriceProduct` | `eprice_product` | `GET /api/eprice/product` |
| `EpriceSearch` | `eprice_search` | `GET /api/eprice/search` |
| `EtsyCategoryListings` | `etsy_category_listings` | `GET /api/etsy/category-listings` |
| `EtsyProduct` | `etsy_product` | `GET /api/etsy/product` |
| `EtsySearch` | `etsy_search` | `GET /api/etsy/search` |
| `EtsyShop` | `etsy_shop` | `GET /api/etsy/shop` |
| `EtsyShopListings` | `etsy_shop_listings` | `GET /api/etsy/shop-listings` |
| `EtsyShopReviews` | `etsy_shop_reviews` | `GET /api/etsy/shop-reviews` |
| `EuronicsProduct` | `euronics_product` | `GET /api/euronics/product` |
| `EuronicsSearch` | `euronics_search` | `GET /api/euronics/search` |
| `EventbriteSearch` | `eventbrite_search` | `GET /api/eventbrite/search` |
| `FacebookAd` | `facebook_ad` | `GET /api/facebook/ad` |
| `FacebookAdsSearch` | `facebook_ads_search` | `GET /api/facebook/ads-search` |
| `FacebookCityEvents` | `facebook_city_events` | `GET /api/facebook/city-events` |
| `FacebookCommentReplies` | `facebook_comment_replies` | `GET /api/facebook/comment-replies` |
| `FacebookCompanyAds` | `facebook_company_ads` | `GET /api/facebook/company-ads` |
| `FacebookEvent` | `facebook_event` | `GET /api/facebook/event` |
| `FacebookFollowers` | `facebook_followers` | `GET /api/facebook/followers` |
| `FacebookGroupPosts` | `facebook_group_posts` | `GET /api/facebook/group-posts` |
| `FacebookHashtagPosts` | `facebook_hashtag_posts` | `GET /api/facebook/hashtag-posts` |
| `FacebookMarketplaceBrowse` | `facebook_marketplace_browse` | `GET /api/facebook/marketplace-browse` |
| `FacebookMarketplaceItem` | `facebook_marketplace_item` | `GET /api/facebook/marketplace-item` |
| `FacebookMarketplaceLocations` | `facebook_marketplace_locations` | `GET /api/facebook/marketplace-locations` |
| `FacebookPagePosts` | `facebook_page_posts` | `GET /api/facebook/page-posts` |
| `FacebookPageReviews` | `facebook_page_reviews` | `GET /api/facebook/page-reviews` |
| `FacebookPost` | `facebook_post` | `GET /api/facebook/post` |
| `FacebookPostComments` | `facebook_post_comments` | `GET /api/facebook/post-comments` |
| `FacebookPostTranscript` | `facebook_post_transcript` | `GET /api/facebook/post-transcript` |
| `FacebookProfile` | `facebook_profile` | `GET /api/facebook/profile` |
| `FacebookProfileEvents` | `facebook_profile_events` | `GET /api/facebook/profile-events` |
| `FacebookProfilePhotos` | `facebook_profile_photos` | `GET /api/facebook/profile-photos` |
| `FacebookProfilePosts` | `facebook_profile_posts` | `GET /api/facebook/profile-posts` |
| `FacebookProfileReels` | `facebook_profile_reels` | `GET /api/facebook/profile-reels` |
| `FacebookReel` | `facebook_reel` | `GET /api/facebook/reel` |
| `FacebookSearchEvents` | `facebook_search_events` | `GET /api/facebook/search-events` |
| `FacebookSearchPages` | `facebook_search_pages` | `GET /api/facebook/search-pages` |
| `FacebookSearchProfiles` | `facebook_search_profiles` | `GET /api/facebook/search-profiles` |
| `FacebookSearchVideos` | `facebook_search_videos` | `GET /api/facebook/search-videos` |
| `FarmaVazquezProduct` | `farmavazquez_product` | `GET /api/farmavazquez/product` |
| `FarmaVazquezSearch` | `farmavazquez_search` | `GET /api/farmavazquez/search` |
| `FiverrSearch` | `fiverr_search` | `GET /api/fiverr/search` |
| `FnacProduct` | `fnac_product` | `GET /api/fnac/product` |
| `FnacSearch` | `fnac_search` | `GET /api/fnac/search` |
| `G2Alternatives` | `g2_alternatives` | `GET /api/g2/alternatives` |
| `G2Category` | `g2_category` | `GET /api/g2/category` |
| `G2Compare` | `g2_compare` | `GET /api/g2/compare` |
| `G2Product` | `g2_product` | `GET /api/g2/product` |
| `G2Reviews` | `g2_reviews` | `GET /api/g2/reviews` |
| `G2Vendor` | `g2_vendor` | `GET /api/g2/vendor` |
| `GameProduct` | `game_product` | `GET /api/game/product` |
| `GameSearch` | `game_search` | `GET /api/game/search` |
| `GitHubContributors` | `github_contributors` | `GET /api/github/contributors` |
| `GitHubForks` | `github_forks` | `GET /api/github/forks` |
| `GitHubIssueComments` | `github_issue_comments` | `GET /api/github/issue-comments` |
| `GitHubIssues` | `github_issues` | `GET /api/github/issues` |
| `GitHubReadme` | `github_readme` | `GET /api/github/readme` |
| `GitHubReleases` | `github_releases` | `GET /api/github/releases` |
| `GitHubRepository` | `github_repository` | `GET /api/github/repository` |
| `GitHubSearch` | `github_search` | `GET /api/github/search` |
| `GitHubSearchIssues` | `github_search_issues` | `GET /api/github/search-issues` |
| `GitHubTrendingDevelopers` | `github_trending_developers` | `GET /api/github/trending-developers` |
| `GitHubTrendingRepositories` | `github_trending_repositories` | `GET /api/github/trending-repositories` |
| `GitHubUser` | `github_user` | `GET /api/github/user` |
| `GitHubUserActivity` | `github_user_activity` | `GET /api/github/user-activity` |
| `GitHubUserContributions` | `github_user_contributions` | `GET /api/github/user-contributions` |
| `GitHubUserFollowers` | `github_user_followers` | `GET /api/github/user-followers` |
| `GitHubUserFollowing` | `github_user_following` | `GET /api/github/user-following` |
| `GitHubUserPullRequests` | `github_user_pull_requests` | `GET /api/github/user-pull-requests` |
| `GitHubUserRepositories` | `github_user_repositories` | `GET /api/github/user-repositories` |
| `GlassdoorCompany` | `glassdoor_company` | `GET /api/glassdoor/company` |
| `GlassdoorInterviews` | `glassdoor_interviews` | `GET /api/glassdoor/interviews` |
| `GlassdoorReviews` | `glassdoor_reviews` | `GET /api/glassdoor/reviews` |
| `GlassdoorSalaries` | `glassdoor_salaries` | `GET /api/glassdoor/salaries` |
| `GlassdoorSearch` | `glassdoor_search` | `GET /api/glassdoor/search` |
| `GlassdoorSearchCompanies` | `glassdoor_search_companies` | `GET /api/glassdoor/search-companies` |
| `GoogleAds` | `google_ads` | `GET /api/google/ads` |
| `GoogleAdsAdvertisers` | `google_ads_advertisers` | `GET /api/google-ads/advertisers` |
| `GoogleAdsCompany` | `google_ads_company` | `GET /api/google-ads/company` |
| `GoogleAdsCreative` | `google_ads_creative` | `GET /api/google-ads/creative` |
| `GoogleAiMode` | `google_ai_mode` | `GET /api/google/ai-mode` |
| `GoogleAiOverview` | `google_ai_overview` | `GET /api/google/ai-overview` |
| `GoogleAutocomplete` | `google_autocomplete` | `GET /api/google/autocomplete` |
| `GoogleContributorReviews` | `google_contributor_reviews` | `GET /api/google/contributor-reviews` |
| `GoogleEvents` | `google_events` | `GET /api/google/events` |
| `GoogleFlights` | `google_flights` | `GET /api/google/flights` |
| `GoogleFlightsCalendar` | `google_flights_calendar` | `GET /api/google/flights/calendar` |
| `GoogleGemini` | `google_gemini` | `GET /api/google/gemini` |
| `GoogleHotels` | `google_hotels` | `GET /api/google/hotels` |
| `GoogleHotelsDetails` | `google_hotels_details` | `GET /api/google/hotels/details` |
| `GoogleImages` | `google_images` | `GET /api/google/images` |
| `GoogleJobs` | `google_jobs` | `GET /api/google/jobs` |
| `GoogleLens` | `google_lens` | `GET /api/google/lens` |
| `GoogleLocal` | `google_local` | `GET /api/google/local` |
| `GoogleLocalServices` | `google_local_services` | `GET /api/google/local-services` |
| `GoogleMaps` | `google_maps` | `GET /api/google/maps` |
| `GoogleMapsAbout` | `google_maps_about` | `GET /api/google/maps/about` |
| `GoogleMapsDirections` | `google_maps_directions` | `POST /api/google/maps/directions` |
| `GoogleMapsImage` | `google_maps_image` | `GET /api/google/maps/image` |
| `GoogleMapsLiveFootTraffic` | `google_maps_live_foot_traffic` | `GET /api/google/maps/popular-times` |
| `GoogleMapsMenu` | `google_maps_menu` | `GET /api/google/maps/menu` |
| `GoogleMapsPhoto` | `google_maps_photo` | `GET /api/google/maps/photo-meta` |
| `GoogleMapsPhotos` | `google_maps_photos` | `GET /api/google/maps/photos` |
| `GoogleMapsPosts` | `google_maps_posts` | `GET /api/google/maps/posts` |
| `GoogleMapsTraffic` | `google_maps_traffic` | `GET /api/google/maps/traffic` |
| `GoogleNews` | `google_news` | `GET /api/google/news` |
| `GooglePatents` | `google_patents` | `GET /api/google/patents` |
| `GooglePlayApps` | `google_play_apps` | `GET /api/google/play/apps` |
| `GooglePlayBooks` | `google_play_books` | `GET /api/google/play/books` |
| `GooglePlayGames` | `google_play_games` | `GET /api/google/play/games` |
| `GooglePlayMovies` | `google_play_movies` | `GET /api/google/play/movies` |
| `GooglePlayProduct` | `google_play_product` | `GET /api/google/play/product` |
| `GooglePlayPublisherApps` | `google_play_publisher_apps` | `GET /api/google/play/publisher-apps` |
| `GooglePlayReviews` | `google_play_reviews` | `GET /api/google/play/reviews` |
| `GoogleReverseImageSearch` | `google_reverse_image_search` | `GET /api/google/reverse-image-search` |
| `GoogleReviews` | `google_reviews` | `GET /api/google/reviews` |
| `GoogleScholar` | `google_scholar` | `GET /api/google/scholar` |
| `GoogleSearch` | `google_search` | `GET /api/google/search` |
| `GoogleShopping` | `google_shopping` | `GET /api/google/shopping` |
| `GoogleShoppingGiftGuide` | `google_shopping_gift_guide` | `GET /api/google/shopping/gift-guide` |
| `GoogleShoppingMerchantUrls` | `google_shopping_merchant_urls` | `POST /api/google/shopping/merchant-urls` |
| `GoogleShoppingProduct` | `google_shopping_product` | `GET /api/google/shopping/product` |
| `GoogleTrends` | `google_trends` | `GET /api/google/trends` |
| `GoogleTrendsRising` | `google_trends_rising` | `POST /api/google/trends/rising` |
| `GoogleVideos` | `google_videos` | `GET /api/google/videos` |
| `GreenhouseJob` | `greenhouse_job` | `GET /api/greenhouse/job` |
| `GreenhouseJobs` | `greenhouse_jobs` | `GET /api/greenhouse/jobs` |
| `HackerNewsItem` | `hackernews_item` | `GET /api/hackernews/item` |
| `HackerNewsSearch` | `hackernews_search` | `GET /api/hackernews/search` |
| `HackerNewsStories` | `hackernews_stories` | `GET /api/hackernews/stories` |
| `HackerNewsStoryComments` | `hackernews_story_comments` | `GET /api/hackernews/story-comments` |
| `HackerNewsUser` | `hackernews_user` | `GET /api/hackernews/user` |
| `HeurekaProduct` | `heureka_product` | `GET /api/heureka/product` |
| `HeurekaSearch` | `heureka_search` | `GET /api/heureka/search` |
| `HomeDepotProduct` | `homedepot_product` | `GET /api/homedepot/product` |
| `HomeDepotSearch` | `homedepot_search` | `GET /api/homedepot/search` |
| `HomesProperty` | `homes_property` | `GET /api/homes/property` |
| `HomesSearch` | `homes_search` | `GET /api/homes/search` |
| `HuggingFaceCollection` | `huggingface_collection` | `GET /api/huggingface/collection` |
| `HuggingFaceCollections` | `huggingface_collections` | `GET /api/huggingface/collections` |
| `HuggingFaceCommits` | `huggingface_commits` | `GET /api/huggingface/commits` |
| `HuggingFaceDailyPapers` | `huggingface_daily_papers` | `GET /api/huggingface/daily-papers` |
| `HuggingFaceDataset` | `huggingface_dataset` | `GET /api/huggingface/dataset` |
| `HuggingFaceDatasetSchema` | `huggingface_dataset_schema` | `GET /api/huggingface/dataset-schema` |
| `HuggingFaceDatasetSplits` | `huggingface_dataset_splits` | `GET /api/huggingface/dataset-splits` |
| `HuggingFaceDatasets` | `huggingface_datasets` | `GET /api/huggingface/datasets` |
| `HuggingFaceDiscussions` | `huggingface_discussions` | `GET /api/huggingface/discussions` |
| `HuggingFaceFiles` | `huggingface_files` | `GET /api/huggingface/files` |
| `HuggingFaceModel` | `huggingface_model` | `GET /api/huggingface/model` |
| `HuggingFaceModels` | `huggingface_models` | `GET /api/huggingface/models` |
| `HuggingFaceOrganization` | `huggingface_organization` | `GET /api/huggingface/organization` |
| `HuggingFacePaper` | `huggingface_paper` | `GET /api/huggingface/paper` |
| `HuggingFacePaperSearch` | `huggingface_paper_search` | `GET /api/huggingface/paper-search` |
| `HuggingFaceRefs` | `huggingface_refs` | `GET /api/huggingface/refs` |
| `HuggingFaceSpace` | `huggingface_space` | `GET /api/huggingface/space` |
| `HuggingFaceSpaces` | `huggingface_spaces` | `GET /api/huggingface/spaces` |
| `HuggingFaceUser` | `huggingface_user` | `GET /api/huggingface/user` |
| `IdealoProduct` | `idealo_product` | `GET /api/idealo/product` |
| `IdealoSearch` | `idealo_search` | `GET /api/idealo/search` |
| `IkeaProduct` | `ikea_product` | `GET /api/ikea/product` |
| `IkeaSearch` | `ikea_search` | `GET /api/ikea/search` |
| `IndeedCompany` | `indeed_company` | `GET /api/indeed/company` |
| `IndeedCompanyReviews` | `indeed_company_reviews` | `GET /api/indeed/company-reviews` |
| `IndeedSalaries` | `indeed_salaries` | `GET /api/indeed/salaries` |
| `IndeedSearch` | `indeed_search` | `GET /api/indeed/search` |
| `InstagramAudioReels` | `instagram_audio_reels` | `GET /api/instagram/audio-reels` |
| `InstagramBasicProfile` | `instagram_basic_profile` | `GET /api/instagram/basic-profile` |
| `InstagramComments` | `instagram_comments` | `GET /api/instagram/comments` |
| `InstagramEmbed` | `instagram_embed` | `GET /api/instagram/embed` |
| `InstagramHashtagPosts` | `instagram_hashtag_posts` | `GET /api/instagram/hashtag-posts` |
| `InstagramHighlight` | `instagram_highlight` | `GET /api/instagram/highlight` |
| `InstagramHighlights` | `instagram_highlights` | `GET /api/instagram/highlights` |
| `InstagramLocation` | `instagram_location` | `GET /api/instagram/location` |
| `InstagramLocationPosts` | `instagram_location_posts` | `GET /api/instagram/location-posts` |
| `InstagramPost` | `instagram_post` | `GET /api/instagram/post` |
| `InstagramPosts` | `instagram_posts` | `GET /api/instagram/posts` |
| `InstagramProfile` | `instagram_profile` | `GET /api/instagram/profile` |
| `InstagramProfilePostCount` | `instagram_profile_post_count` | `GET /api/instagram/profile-post-count` |
| `InstagramReels` | `instagram_reels` | `GET /api/instagram/reels` |
| `InstagramSearchAudio` | `instagram_search_audio` | `GET /api/instagram/search-audio` |
| `InstagramSearchHashtags` | `instagram_search_hashtags` | `GET /api/instagram/search-hashtags` |
| `InstagramSearchLocations` | `instagram_search_locations` | `GET /api/instagram/search-locations` |
| `InstagramSearchPopular` | `instagram_search_popular` | `GET /api/instagram/search-popular` |
| `InstagramSearchProfiles` | `instagram_search_profiles` | `GET /api/instagram/search-profiles` |
| `InstagramSearchReels` | `instagram_search_reels` | `GET /api/instagram/search-reels` |
| `InstagramSimilarProfiles` | `instagram_similar_profiles` | `GET /api/instagram/similar-profiles` |
| `InstagramSuggestedProfiles` | `instagram_suggested_profiles` | `GET /api/instagram/suggested-profiles` |
| `InstagramTaggedPosts` | `instagram_tagged_posts` | `GET /api/instagram/tagged-posts` |
| `InstagramTrendingReels` | `instagram_trending_reels` | `GET /api/instagram/trending-reels` |
| `JdProduct` | `jd_product` | `GET /api/jd/product` |
| `JdShop` | `jd_shop` | `GET /api/jd/shop` |
| `JdShopProducts` | `jd_shop_products` | `GET /api/jd/shop-products` |
| `KaggleDataset` | `kaggle_dataset` | `GET /api/kaggle/dataset` |
| `KaggleDatasets` | `kaggle_datasets` | `GET /api/kaggle/datasets` |
| `KaggleFiles` | `kaggle_files` | `GET /api/kaggle/files` |
| `KaggleModels` | `kaggle_models` | `GET /api/kaggle/models` |
| `KauflandProduct` | `kaufland_product` | `GET /api/kaufland/product` |
| `KauflandSearch` | `kaufland_search` | `GET /api/kaufland/search` |
| `KickClip` | `kick_clip` | `GET /api/kick/clip` |
| `KickClipTranscript` | `kick_clip_transcript` | `GET /api/kick/clip-transcript` |
| `KrogerProduct` | `kroger_product` | `GET /api/kroger/product` |
| `KrogerSearch` | `kroger_search` | `GET /api/kroger/search` |
| `KuaishouTrending` | `kuaishou_trending` | `GET /api/kuaishou/trending` |
| `KuantoKustaProduct` | `kuantokusta_product` | `GET /api/kuantokusta/product` |
| `KuantoKustaSearch` | `kuantokusta_search` | `GET /api/kuantokusta/search` |
| `LeroyMerlinProduct` | `leroymerlin_product` | `GET /api/leroymerlin/product` |
| `LeroyMerlinSearch` | `leroymerlin_search` | `GET /api/leroymerlin/search` |
| `LevelsSearch` | `levels_search` | `GET /api/levels/search` |
| `LeverJobs` | `lever_jobs` | `GET /api/lever/jobs` |
| `LinkedInAd` | `linkedin_ad` | `GET /api/linkedin/ad` |
| `LinkedInAdsSearch` | `linkedin_ads_search` | `GET /api/linkedin/ads-search` |
| `LinkedInCompany` | `linkedin_company` | `GET /api/linkedin/company` |
| `LinkedInCompanyEmployees` | `linkedin_company_employees` | `GET /api/linkedin/company-employees` |
| `LinkedInCompanyPosts` | `linkedin_company_posts` | `GET /api/linkedin/company-posts` |
| `LinkedInJob` | `linkedin_job` | `GET /api/linkedin/job` |
| `LinkedInJobs` | `linkedin_jobs` | `GET /api/linkedin/jobs` |
| `LinkedInPost` | `linkedin_post` | `GET /api/linkedin/post` |
| `LinkedInPostComments` | `linkedin_post_comments` | `GET /api/linkedin/post-comments` |
| `LinkedInPostTranscript` | `linkedin_post_transcript` | `GET /api/linkedin/post-transcript` |
| `LinkedInProfile` | `linkedin_profile` | `GET /api/linkedin/profile` |
| `LinkedInProfileComments` | `linkedin_profile_comments` | `GET /api/linkedin/profile-comments` |
| `LinkedInProfilePosts` | `linkedin_profile_posts` | `GET /api/linkedin/profile-posts` |
| `LinkedInSearchCompanies` | `linkedin_search_companies` | `GET /api/linkedin/search-companies` |
| `LinkedInSearchPosts` | `linkedin_search_posts` | `GET /api/linkedin/search-posts` |
| `LinkedInSearchServices` | `linkedin_search_services` | `GET /api/linkedin/search-services` |
| `LinkmeProfile` | `linkme_profile` | `GET /api/linkme/profile` |
| `LinktreeProfile` | `linktree_profile` | `GET /api/linktree/profile` |
| `LnkBioProfile` | `lnkbio_profile` | `GET /api/lnkbio/profile` |
| `ManoManoProduct` | `manomano_product` | `GET /api/manomano/product` |
| `ManoManoSearch` | `manomano_search` | `GET /api/manomano/search` |
| `MediaMarktProduct` | `mediamarkt_product` | `GET /api/mediamarkt/product` |
| `MediaMarktSearch` | `mediamarkt_search` | `GET /api/mediamarkt/search` |
| `MercariProduct` | `mercari_product` | `GET /api/mercari/product` |
| `MercariSearch` | `mercari_search` | `GET /api/mercari/search` |
| `NaturitasProduct` | `naturitas_product` | `GET /api/naturitas/product` |
| `NaturitasSearch` | `naturitas_search` | `GET /api/naturitas/search` |
| `NaverAiOverview` | `naver_ai_overview` | `GET /api/naver/ai-overview` |
| `NaverBlogSearch` | `naver_blog_search` | `GET /api/naver/blog-search` |
| `NaverSearch` | `naver_search` | `GET /api/naver/search` |
| `NextdoorBusiness` | `nextdoor_business` | `GET /api/nextdoor/business` |
| `NextdoorSearch` | `nextdoor_search` | `GET /api/nextdoor/search` |
| `NpmPackage` | `npm_package` | `GET /api/npm/package` |
| `NpmSearch` | `npm_search` | `GET /api/npm/search` |
| `OnBuyProduct` | `onbuy_product` | `GET /api/onbuy/product` |
| `OnBuySearch` | `onbuy_search` | `GET /api/onbuy/search` |
| `OpenAlexAuthor` | `openalex_author` | `GET /api/openalex/author` |
| `OpenAlexAuthorWorks` | `openalex_author_works` | `GET /api/openalex/author-works` |
| `OpenAlexAuthors` | `openalex_authors` | `GET /api/openalex/authors` |
| `OpenAlexCitations` | `openalex_citations` | `GET /api/openalex/citations` |
| `OpenAlexInstitution` | `openalex_institution` | `GET /api/openalex/institution` |
| `OpenAlexInstitutionWorks` | `openalex_institution_works` | `GET /api/openalex/institution-works` |
| `OpenAlexInstitutions` | `openalex_institutions` | `GET /api/openalex/institutions` |
| `OpenAlexReferences` | `openalex_references` | `GET /api/openalex/references` |
| `OpenAlexRelatedWorks` | `openalex_related_works` | `GET /api/openalex/related-works` |
| `OpenAlexSource` | `openalex_source` | `GET /api/openalex/source` |
| `OpenAlexSourceWorks` | `openalex_source_works` | `GET /api/openalex/source-works` |
| `OpenAlexSources` | `openalex_sources` | `GET /api/openalex/sources` |
| `OpenAlexTopic` | `openalex_topic` | `GET /api/openalex/topic` |
| `OpenAlexTopicWorks` | `openalex_topic_works` | `GET /api/openalex/topic-works` |
| `OpenAlexTopics` | `openalex_topics` | `GET /api/openalex/topics` |
| `OpenAlexTrends` | `openalex_trends` | `GET /api/openalex/trends` |
| `OpenAlexWork` | `openalex_work` | `GET /api/openalex/work` |
| `OpenAlexWorks` | `openalex_works` | `GET /api/openalex/works` |
| `OpenReviewSearch` | `openreview_search` | `GET /api/openreview/search` |
| `PcComponentesProduct` | `pccomponentes_product` | `GET /api/pccomponentes/product` |
| `PcComponentesSearch` | `pccomponentes_search` | `GET /api/pccomponentes/search` |
| `PcdigaProduct` | `pcdiga_product` | `GET /api/pcdiga/product` |
| `PcdigaSearch` | `pcdiga_search` | `GET /api/pcdiga/search` |
| `PexelsSearchPhotos` | `pexels_search_photos` | `GET /api/pexels/search-photos` |
| `PharmaGddProduct` | `pharmagdd_product` | `GET /api/pharmagdd/product` |
| `PharmaGddSearch` | `pharmagdd_search` | `GET /api/pharmagdd/search` |
| `PillarProfile` | `pillar_profile` | `GET /api/pillar/profile` |
| `PinterestBoard` | `pinterest_board` | `GET /api/pinterest/board` |
| `PinterestPin` | `pinterest_pin` | `GET /api/pinterest/pin` |
| `PinterestProfile` | `pinterest_profile` | `GET /api/pinterest/profile` |
| `PinterestSearch` | `pinterest_search` | `GET /api/pinterest/search` |
| `PinterestTopic` | `pinterest_topic` | `GET /api/pinterest/topic` |
| `PinterestUserBoards` | `pinterest_user_boards` | `GET /api/pinterest/user-boards` |
| `PolymarketMarkets` | `polymarket_markets` | `GET /api/polymarket/markets` |
| `ProductHuntLaunches` | `producthunt_launches` | `GET /api/producthunt/launches` |
| `PromoFarmaProduct` | `promofarma_product` | `GET /api/promofarma/product` |
| `PromoFarmaSearch` | `promofarma_search` | `GET /api/promofarma/search` |
| `PropertyRecords` | `property_records` | `GET /api/property/records` |
| `PyPIProject` | `pypi_project` | `GET /api/pypi/project` |
| `PyPIReleases` | `pypi_releases` | `GET /api/pypi/releases` |
| `RadioPopularProduct` | `radiopopular_product` | `GET /api/radiopopular/product` |
| `RadioPopularSearch` | `radiopopular_search` | `GET /api/radiopopular/search` |
| `RealtorProperty` | `realtor_property` | `GET /api/realtor/property` |
| `RealtorSearch` | `realtor_search` | `GET /api/realtor/search` |
| `RedditComment` | `reddit_comment` | `GET /api/reddit/comment` |
| `RedditCommentReplies` | `reddit_comment_replies` | `GET /api/reddit/comment-replies` |
| `RedditPopularPosts` | `reddit_popular_posts` | `GET /api/reddit/popular-posts` |
| `RedditPost` | `reddit_post` | `GET /api/reddit/post` |
| `RedditProfile` | `reddit_profile` | `GET /api/reddit/profile` |
| `RedditSearch` | `reddit_search` | `GET /api/reddit/search` |
| `RedditSearchSubreddits` | `reddit_search_subreddits` | `GET /api/reddit/search-subreddits` |
| `RedditSearchUsers` | `reddit_search_users` | `GET /api/reddit/search-users` |
| `RedditSubreddit` | `reddit_subreddit` | `GET /api/reddit/subreddit` |
| `RedditSubredditPosts` | `reddit_subreddit_posts` | `GET /api/reddit/subreddit-posts` |
| `RedditSubredditRules` | `reddit_subreddit_rules` | `GET /api/reddit/subreddit-rules` |
| `RedditSubredditSearch` | `reddit_subreddit_search` | `GET /api/reddit/subreddit-search` |
| `RedditTranscript` | `reddit_transcript` | `GET /api/reddit/transcript` |
| `RedditTrendingSearches` | `reddit_trending_searches` | `GET /api/reddit/trending-searches` |
| `RedditUserComments` | `reddit_user_comments` | `GET /api/reddit/user-comments` |
| `RedditUserPosts` | `reddit_user_posts` | `GET /api/reddit/user-posts` |
| `RedfinProperty` | `redfin_property` | `GET /api/redfin/property` |
| `RedfinSearch` | `redfin_search` | `GET /api/redfin/search` |
| `RedNoteCommentReplies` | `rednote_comment_replies` | `GET /api/rednote/comment-replies` |
| `RedNoteComments` | `rednote_comments` | `GET /api/rednote/comments` |
| `RedNoteNote` | `rednote_note` | `GET /api/rednote/note` |
| `RedNoteProfile` | `rednote_profile` | `GET /api/rednote/profile` |
| `RedNoteProfileNotes` | `rednote_profile_notes` | `GET /api/rednote/profile-notes` |
| `RedNoteTopic` | `rednote_topic` | `GET /api/rednote/topic` |
| `RemoteOkJobs` | `remoteok_jobs` | `GET /api/remoteok/jobs` |
| `RumbleChannelVideos` | `rumble_channel_videos` | `GET /api/rumble/channel-videos` |
| `RumbleTranscript` | `rumble_transcript` | `GET /api/rumble/transcript` |
| `RumbleVideo` | `rumble_video` | `GET /api/rumble/video` |
| `RumbleVideoComments` | `rumble_video_comments` | `GET /api/rumble/video-comments` |
| `SamsClubProduct` | `samsclub_product` | `GET /api/samsclub/product` |
| `SamsClubSearch` | `samsclub_search` | `GET /api/samsclub/search` |
| `SecFilings` | `sec_filings` | `GET /api/sec/filings` |
| `ShopeeCategories` | `shopee_categories` | `GET /api/shopee/categories` |
| `ShopeeSearchSuggestions` | `shopee_search_suggestions` | `GET /api/shopee/search-suggestions` |
| `ShopeeShop` | `shopee_shop` | `GET /api/shopee/shop` |
| `ShopeeTrendingSearches` | `shopee_trending_searches` | `GET /api/shopee/trending-searches` |
| `ShopifyProduct` | `shopify_product` | `GET /api/shopify/product` |
| `ShopifyProducts` | `shopify_products` | `GET /api/shopify/products` |
| `ShopifySearch` | `shopify_search` | `GET /api/shopify/search` |
| `ShopifyStore` | `shopify_store` | `GET /api/shopify/store` |
| `SkroutzProduct` | `skroutz_product` | `GET /api/skroutz/product` |
| `SkroutzSearch` | `skroutz_search` | `GET /api/skroutz/search` |
| `SlickdealsDeal` | `slickdeals_deal` | `GET /api/slickdeals/deal` |
| `SlickdealsSearch` | `slickdeals_search` | `GET /api/slickdeals/search` |
| `SnapchatProfile` | `snapchat_profile` | `GET /api/snapchat/profile` |
| `SnapchatSpotlight` | `snapchat_spotlight` | `GET /api/snapchat/spotlight` |
| `SnapchatSpotlightComments` | `snapchat_spotlight_comments` | `GET /api/snapchat/spotlight/comments` |
| `SoundCloudArtist` | `soundcloud_artist` | `GET /api/soundcloud/artist` |
| `SoundCloudArtistTracks` | `soundcloud_artist_tracks` | `GET /api/soundcloud/artist-tracks` |
| `SoundCloudTrack` | `soundcloud_track` | `GET /api/soundcloud/track` |
| `SpotifyAlbum` | `spotify_album` | `GET /api/spotify/album` |
| `SpotifyArtist` | `spotify_artist` | `GET /api/spotify/artist` |
| `SpotifyItem` | `spotify_item` | `GET /api/spotify/item` |
| `SpotifyPlayCount` | `spotify_play_count` | `GET /api/spotify/play-count` |
| `SpotifyPodcast` | `spotify_podcast` | `GET /api/spotify/podcast` |
| `SpotifyPodcastEpisodes` | `spotify_podcast_episodes` | `GET /api/spotify/podcast-episodes` |
| `SpotifySearch` | `spotify_search` | `GET /api/spotify/search` |
| `SpotifyTrack` | `spotify_track` | `GET /api/spotify/track` |
| `SprinterProduct` | `sprinter_product` | `GET /api/sprinter/product` |
| `SprinterSearch` | `sprinter_search` | `GET /api/sprinter/search` |
| `SproutsProduct` | `sprouts_product` | `GET /api/sprouts/product` |
| `SproutsSearch` | `sprouts_search` | `GET /api/sprouts/search` |
| `StackOverflowAnswers` | `stackoverflow_answers` | `GET /api/stackoverflow/answers` |
| `StackOverflowComments` | `stackoverflow_comments` | `GET /api/stackoverflow/comments` |
| `StackOverflowQuestion` | `stackoverflow_question` | `GET /api/stackoverflow/question` |
| `StackOverflowSearch` | `stackoverflow_search` | `GET /api/stackoverflow/search` |
| `SteamApp` | `steam_app` | `GET /api/steam/app` |
| `SteamSearch` | `steam_search` | `GET /api/steam/search` |
| `SubstackPosts` | `substack_posts` | `GET /api/substack/posts` |
| `TaobaoProduct` | `taobao_product` | `GET /api/taobao/product` |
| `TaobaoReviews` | `taobao_reviews` | `GET /api/taobao/reviews` |
| `TaobaoShop` | `taobao_shop` | `GET /api/taobao/shop` |
| `TargetProduct` | `target_product` | `GET /api/target/product` |
| `TargetReviews` | `target_reviews` | `GET /api/target/reviews` |
| `TargetSearch` | `target_search` | `GET /api/target/search` |
| `TelegramChannel` | `telegram_channel` | `GET /api/telegram/channel` |
| `TelegramChannelSearch` | `telegram_channel_search` | `GET /api/telegram/channel-search` |
| `TelegramPost` | `telegram_post` | `GET /api/telegram/post` |
| `TelegramPostComments` | `telegram_post_comments` | `GET /api/telegram/post-comments` |
| `TelegramPosts` | `telegram_posts` | `GET /api/telegram/posts` |
| `TemuProduct` | `temu_product` | `GET /api/temu/product` |
| `ThreadsPost` | `threads_post` | `GET /api/threads/post` |
| `ThreadsPosts` | `threads_posts` | `GET /api/threads/posts` |
| `ThreadsProfile` | `threads_profile` | `GET /api/threads/profile` |
| `ThreadsSearch` | `threads_search` | `GET /api/threads/search` |
| `ThreadsSearchUsers` | `threads_search_users` | `GET /api/threads/search-users` |
| `Tien21Product` | `tien21_product` | `GET /api/tien21/product` |
| `Tien21Search` | `tien21_search` | `GET /api/tien21/search` |
| `TiendanimalProduct` | `tiendanimal_product` | `GET /api/tiendanimal/product` |
| `TiendanimalSearch` | `tiendanimal_search` | `GET /api/tiendanimal/search` |
| `TikTokAdsAd` | `tiktok_ads_ad` | `GET /api/tiktok-ads/ad` |
| `TikTokAdsSearch` | `tiktok_ads_search` | `GET /api/tiktok-ads/search` |
| `TikTokCollectionVideos` | `tiktok_collection_videos` | `GET /api/tiktok/collection-videos` |
| `TikTokCommentReplies` | `tiktok_comment_replies` | `GET /api/tiktok/comment-replies` |
| `TikTokComments` | `tiktok_comments` | `GET /api/tiktok/comments` |
| `TikTokFollowers` | `tiktok_followers` | `GET /api/tiktok/followers` |
| `TikTokFollowing` | `tiktok_following` | `GET /api/tiktok/following` |
| `TikTokLive` | `tiktok_live` | `GET /api/tiktok/live` |
| `TikTokPlaylistVideos` | `tiktok_playlist_videos` | `GET /api/tiktok/playlist-videos` |
| `TikTokProfile` | `tiktok_profile` | `GET /api/tiktok/profile` |
| `TikTokProfilePlaylists` | `tiktok_profile_playlists` | `GET /api/tiktok/profile-playlists` |
| `TikTokProfileRegion` | `tiktok_profile_region` | `GET /api/tiktok/profile-region` |
| `TikTokProfileReposts` | `tiktok_profile_reposts` | `GET /api/tiktok/profile-reposts` |
| `TikTokProfileVideos` | `tiktok_profile_videos` | `GET /api/tiktok/profile-videos` |
| `TikTokSearchHashtag` | `tiktok_search_hashtag` | `GET /api/tiktok/search-hashtag` |
| `TikTokSearchLocations` | `tiktok_search_locations` | `GET /api/tiktok/search-locations` |
| `TikTokSearchMusic` | `tiktok_search_music` | `GET /api/tiktok/search-music` |
| `TikTokSearchSuggestions` | `tiktok_search_suggestions` | `GET /api/tiktok/search-suggestions` |
| `TikTokSearchUsers` | `tiktok_search_users` | `GET /api/tiktok/search-users` |
| `TikTokShopCategories` | `tiktok_shop_categories` | `GET /api/tiktok-shop/categories` |
| `TikTokShopCreator` | `tiktok_shop_creator` | `GET /api/tiktok-shop/creator` |
| `TikTokShopProduct` | `tiktok_shop_product` | `GET /api/tiktok-shop/product` |
| `TikTokShopProductReviews` | `tiktok_shop_product_reviews` | `GET /api/tiktok-shop/product-reviews` |
| `TikTokShopSearch` | `tiktok_shop_search` | `GET /api/tiktok-shop/search` |
| `TikTokShopSearchSuggestions` | `tiktok_shop_search_suggestions` | `GET /api/tiktok-shop/search-suggestions` |
| `TikTokShopStoreProducts` | `tiktok_shop_store_products` | `GET /api/tiktok-shop/store-products` |
| `TikTokSimilarProfiles` | `tiktok_similar_profiles` | `GET /api/tiktok/similar-profiles` |
| `TikTokSong` | `tiktok_song` | `GET /api/tiktok/song` |
| `TikTokSongVideos` | `tiktok_song_videos` | `GET /api/tiktok/song-videos` |
| `TikTokTranscript` | `tiktok_transcript` | `GET /api/tiktok/transcript` |
| `TikTokTrendingFeed` | `tiktok_trending_feed` | `GET /api/tiktok/trending-feed` |
| `TikTokTrendingHashtags` | `tiktok_trending_hashtags` | `GET /api/tiktok/trending-hashtags` |
| `TikTokUserLive` | `tiktok_user_live` | `GET /api/tiktok/user-live` |
| `TikTokUserShowcase` | `tiktok_user_showcase` | `GET /api/tiktok/user-showcase` |
| `TikTokVideo` | `tiktok_video` | `GET /api/tiktok/video` |
| `ToutiaoArticle` | `toutiao_article` | `GET /api/toutiao/article` |
| `ToutiaoComments` | `toutiao_comments` | `GET /api/toutiao/comments` |
| `ToutiaoProfile` | `toutiao_profile` | `GET /api/toutiao/profile` |
| `ToutiaoUserPosts` | `toutiao_user_posts` | `GET /api/toutiao/user-posts` |
| `ToutiaoVideo` | `toutiao_video` | `GET /api/toutiao/video` |
| `TripHotel` | `trip_hotel` | `GET /api/trip/hotel` |
| `TripadvisorPlace` | `tripadvisor_place` | `GET /api/tripadvisor/place` |
| `TripadvisorReviews` | `tripadvisor_reviews` | `GET /api/tripadvisor/reviews` |
| `TripadvisorSearch` | `tripadvisor_search` | `GET /api/tripadvisor/search` |
| `TrustpilotCompany` | `trustpilot_company` | `GET /api/trustpilot/company` |
| `TrustpilotReviews` | `trustpilot_reviews` | `GET /api/trustpilot/reviews` |
| `TruthSocialPost` | `truthsocial_post` | `GET /api/truthsocial/post` |
| `TruthSocialProfile` | `truthsocial_profile` | `GET /api/truthsocial/profile` |
| `TruthSocialUserPosts` | `truthsocial_user_posts` | `GET /api/truthsocial/user-posts` |
| `TwitchClip` | `twitch_clip` | `GET /api/twitch/clip` |
| `TwitchProfile` | `twitch_profile` | `GET /api/twitch/profile` |
| `TwitchUserSchedule` | `twitch_user_schedule` | `GET /api/twitch/user/schedule` |
| `TwitchUserVideos` | `twitch_user_videos` | `GET /api/twitch/user/videos` |
| `UnsplashSearchPhotos` | `unsplash_search_photos` | `GET /api/unsplash/search-photos` |
| `UpworkJobs` | `upwork_jobs` | `GET /api/upwork/jobs` |
| `UpworkSearchJobs` | `upwork_search_jobs` | `GET /api/upwork/search-jobs` |
| `VrboListing` | `vrbo_listing` | `GET /api/vrbo/listing` |
| `VrboSearch` | `vrbo_search` | `GET /api/vrbo/search` |
| `WalmartProduct` | `walmart_product` | `GET /api/walmart/product` |
| `WalmartReviews` | `walmart_reviews` | `GET /api/walmart/reviews` |
| `WalmartSearch` | `walmart_search` | `GET /api/walmart/search` |
| `WalmartSeller` | `walmart_seller` | `GET /api/walmart/seller` |
| `WalmartSellerProducts` | `walmart_seller_products` | `GET /api/walmart/seller-products` |
| `WalmartStore` | `walmart_store` | `GET /api/walmart/store` |
| `WayfairProduct` | `wayfair_product` | `GET /api/wayfair/product` |
| `WayfairSearch` | `wayfair_search` | `GET /api/wayfair/search` |
| `WebBrand` | `web_brand` | `GET /api/web/brand` |
| `WebExtract` | `web_extract` | `GET /api/web/extract` |
| `WebFetch` | `web_fetch` | `POST /api/web/fetch` |
| `WebScreenshot` | `web_screenshot` | `POST /api/web/screenshot` |
| `WebSitemap` | `web_sitemap` | `GET /api/web/sitemap` |
| `WeChatAccount` | `wechat_account` | `GET /api/wechat/account` |
| `WeChatAccountArticles` | `wechat_account_articles` | `GET /api/wechat/account-articles` |
| `WeChatArticle` | `wechat_article` | `GET /api/wechat/article` |
| `WeChatChannelsVideo` | `wechat_channels_video` | `GET /api/wechat-channels/video` |
| `WeiboCommentReplies` | `weibo_comment_replies` | `GET /api/weibo/comment-replies` |
| `WeiboComments` | `weibo_comments` | `GET /api/weibo/comments` |
| `WeiboHotSearch` | `weibo_hot_search` | `GET /api/weibo/hot-search` |
| `WeiboPost` | `weibo_post` | `GET /api/weibo/post` |
| `WeiboProfile` | `weibo_profile` | `GET /api/weibo/profile` |
| `WeiboProfileArticles` | `weibo_profile_articles` | `GET /api/weibo/profile-articles` |
| `WeiboProfilePosts` | `weibo_profile_posts` | `GET /api/weibo/profile-posts` |
| `WeiboProfileVideos` | `weibo_profile_videos` | `GET /api/weibo/profile-videos` |
| `WeiboSearch` | `weibo_search` | `GET /api/weibo/search` |
| `WholeFoodsProduct` | `wholefoods_product` | `GET /api/wholefoods/product` |
| `WholeFoodsSearch` | `wholefoods_search` | `GET /api/wholefoods/search` |
| `WikipediaArticle` | `wikipedia_article` | `GET /api/wikipedia/article` |
| `WikipediaSearch` | `wikipedia_search` | `GET /api/wikipedia/search` |
| `WorkdayJob` | `workday_job` | `GET /api/workday/job` |
| `WorkdayJobs` | `workday_jobs` | `GET /api/workday/jobs` |
| `WortenProduct` | `worten_product` | `GET /api/worten/product` |
| `WortenSearch` | `worten_search` | `GET /api/worten/search` |
| `XAccountStatus` | `x_account_status` | `GET /api/x/account-status` |
| `XArticle` | `x_article` | `GET /api/x/article` |
| `XCommunity` | `x_community` | `GET /api/x/community` |
| `XCommunityMedia` | `x_community_media` | `GET /api/x/community-media` |
| `XCommunityNotes` | `x_community_notes` | `GET /api/x/community-notes` |
| `XCommunityPosts` | `x_community_posts` | `GET /api/x/community-posts` |
| `XHashflags` | `x_hashflags` | `GET /api/x/hashflags` |
| `XJob` | `x_job` | `GET /api/x/job` |
| `XList` | `x_list` | `GET /api/x/list` |
| `XListPosts` | `x_list_posts` | `GET /api/x/list-posts` |
| `XPost` | `x_post` | `GET /api/x/post` |
| `XPostTranscript` | `x_post_transcript` | `GET /api/x/post-transcript` |
| `XProfile` | `x_profile` | `GET /api/x/profile` |
| `XSearchPosts` | `x_search_posts` | `GET /api/x/search-posts` |
| `XSpace` | `x_space` | `GET /api/x/space` |
| `XThread` | `x_thread` | `GET /api/x/thread` |
| `XUserArticles` | `x_user_articles` | `GET /api/x/user-articles` |
| `XUserHighlights` | `x_user_highlights` | `GET /api/x/user-highlights` |
| `XUserMedia` | `x_user_media` | `GET /api/x/user-media` |
| `XUserPosts` | `x_user_posts` | `GET /api/x/user-posts` |
| `XUserReplies` | `x_user_replies` | `GET /api/x/user-replies` |
| `XUserReposts` | `x_user_reposts` | `GET /api/x/user-reposts` |
| `XianyuTrendingSearches` | `xianyu_trending_searches` | `GET /api/xianyu/trending-searches` |
| `YahooFinanceHistory` | `yahoo_finance_history` | `GET /api/yahoo/finance-history` |
| `YahooFinanceQuote` | `yahoo_finance_quote` | `GET /api/yahoo/finance-quote` |
| `YahooImages` | `yahoo_images` | `GET /api/yahoo/images` |
| `YahooSearch` | `yahoo_search` | `GET /api/yahoo/search` |
| `YandexImages` | `yandex_images` | `GET /api/yandex/images` |
| `YandexSearch` | `yandex_search` | `GET /api/yandex/search` |
| `YelpPlace` | `yelp_place` | `GET /api/yelp/place` |
| `YelpReviews` | `yelp_reviews` | `GET /api/yelp/reviews` |
| `YelpSearch` | `yelp_search` | `GET /api/yelp/search` |
| `YouTubeChannel` | `youtube_channel` | `GET /api/youtube/channel` |
| `YouTubeCommentReplies` | `youtube_comment_replies` | `GET /api/youtube/comment-replies` |
| `YouTubeComments` | `youtube_comments` | `GET /api/youtube/comments` |
| `YouTubeCommunityPost` | `youtube_community_post` | `GET /api/youtube/community-post` |
| `YouTubeCommunityPostComments` | `youtube_community_post_comments` | `GET /api/youtube/community-post-comments` |
| `YouTubePlaylist` | `youtube_playlist` | `GET /api/youtube/playlist` |
| `YouTubeRelatedVideos` | `youtube_related_videos` | `GET /api/youtube/related-videos` |
| `YouTubeSearch` | `youtube_search` | `GET /api/youtube/search` |
| `YouTubeSearchHashtag` | `youtube_search_hashtag` | `GET /api/youtube/search-hashtag` |
| `YouTubeSearchTypeahead` | `youtube_search_typeahead` | `GET /api/youtube/search-typeahead` |
| `YouTubeTrendingShorts` | `youtube_trending_shorts` | `GET /api/youtube/trending-shorts` |
| `YouTubeVideo` | `youtube_video` | `GET /api/youtube/video` |
| `ZalandoProduct` | `zalando_product` | `GET /api/zalando/product` |
| `ZalandoSearch` | `zalando_search` | `GET /api/zalando/search` |
| `ZhihuColumnArticles` | `zhihu_column_articles` | `GET /api/zhihu/column-articles` |
| `ZhihuSearchTopics` | `zhihu_search_topics` | `GET /api/zhihu/search-topics` |
| `ZhihuTrending` | `zhihu_trending` | `GET /api/zhihu/trending` |
| `ZillowAgent` | `zillow_agent` | `GET /api/zillow/agent` |
| `ZillowLocations` | `zillow_locations` | `GET /api/zillow/locations` |
| `ZillowProperty` | `zillow_property` | `GET /api/zillow/property` |
| `ZillowSearch` | `zillow_search` | `GET /api/zillow/search` |
| `ZipRecruiterSearch` | `ziprecruiter_search` | `GET /api/ziprecruiter/search` |
<!-- /endpoints -->

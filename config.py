from pydantic_settings import BaseSettings


GLASGOW_BBOX = "-4.395,55.783,-4.127,55.921"
PROXIMITY_TRANSFER_METRES = 400


class Settings(BaseSettings):
    transitland_api_key: str
    transitland_base_url: str = "https://transit.land/api/v2/rest"

    # Glasgow Queen Street onestop IDs
    # High Level: intercity/long-distance platforms (e.g. Edinburgh, Inverness)
    # Low Level: suburban/Argyle Line platforms
    gqs_high_level_onestop_id: str
    gqs_low_level_onestop_id: str

    # Glasgow Central onestop IDs (leave empty to disable)
    gc_high_level_onestop_id: str = ""
    gc_low_level_onestop_id: str = ""

    # Glasgow Subway stop onestop IDs (comma-separated, leave empty to disable)
    subway_stop_onestop_ids: str = "s-gcuvwzjehs-weststreetsptsubwaystation,s-gcuvvcmj5x-govansptsubwaystation,s-gcuvwrm8zc-kinningparksptsubwaystation,s-gcuvz1qy2k-buchananstreetsptsubwaystation,s-gcuvwxnv2r-shieldsroadsptsubwaystation,s-gcuvyg532d-stgeorgescrosssptsubwaystation,s-gcuvxpdbgr-bridgestreetsptsubwaystation,s-gcuvy012tg-ibroxsptsubwaystation,s-gcuvy7c8u3-hillheadsptsubwaystation,s-gcuvwr8czp-cessnocksptsubwaystation,s-gcuvvfy92h-particksptsubwaystation,s-gcuvz0t2js-stenochsptsubwaystation,s-gcuvz46p07-cowcaddenssptsubwaystation,s-gcuvy4uzd6-kelvinhallsptsubwaystation,s-gcuvyeeeq7-kelvinbridgesptsubwaystation"

    # Departure lookahead window
    departure_window_minutes: int = 60

    # TTL for cached responses (seconds)
    cache_ttl_seconds: int = 1800

    class Config:
        env_file = ".env"


settings = Settings()

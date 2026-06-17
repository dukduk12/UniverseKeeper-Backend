from pydantic import BaseModel


class KpiSummaryResponse(BaseModel):
    total_works: int
    total_requests: int
    conflicted_episodes: int

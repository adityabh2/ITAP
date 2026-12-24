from pydantic import BaseModel, Field


class DeviceCheckIn(BaseModel):
    camera_ok: bool
    microphone_ok: bool
    consent_given: bool
    recording_consent: bool = False


class ProctorEventIn(BaseModel):
    event_type: str = Field(max_length=48)
    source: str = "browser"  # browser | ai | device
    confidence: float | None = Field(None, ge=0, le=1)
    explanation: str | None = Field(None, max_length=1000)
    details: dict = {}
    duration_ms: int | None = Field(None, ge=0, le=86_400_000)  # client-measured duration (recovery events)


class HeartbeatIn(BaseModel):
    camera: bool
    microphone: bool


class ClassifyIn(BaseModel):
    review_status: str  # false_positive | technical_issue | confirmed

from dataclasses import dataclass
import os


@dataclass(frozen=True)
class Settings:
    database_path: str = "./data/hakeem.sqlite3"
    api_key: str = ""
    jwt_secret: str = ""
    token_ttl_seconds: int = 3600
    max_message_chars: int = 12_000
    max_tool_rounds: int = 3
    max_tool_calls: int = 8
    tool_timeout_seconds: float = 20.0

    llm_base_url: str = "http://127.0.0.1:8081/v1"
    llm_model: str = "medgemma"
    llm_api_key: str = ""
    llm_timeout_seconds: float = 90.0

    stt_model: str = "small"
    stt_device: str = "cpu"
    stt_compute_type: str = "int8"
    stt_language: str = ""

    piper_model_path: str = ""
    piper_model_path_ar: str = ""
    piper_model_path_en: str = ""
    piper_executable: str = "piper"

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            database_path=os.getenv("HAKEEM_DATABASE_PATH", cls.database_path),
            api_key=os.getenv("HAKEEM_API_KEY", ""),
            jwt_secret=os.getenv("HAKEEM_JWT_SECRET", ""),
            token_ttl_seconds=int(os.getenv("HAKEEM_TOKEN_TTL_SECONDS", "3600")),
            max_message_chars=int(os.getenv("HAKEEM_MAX_MESSAGE_CHARS", "12000")),
            max_tool_rounds=int(os.getenv("HAKEEM_MAX_TOOL_ROUNDS", "3")),
            max_tool_calls=int(os.getenv("HAKEEM_MAX_TOOL_CALLS", "8")),
            tool_timeout_seconds=float(os.getenv("HAKEEM_TOOL_TIMEOUT_SECONDS", "20")),
            llm_base_url=os.getenv("LLM_BASE_URL", cls.llm_base_url).rstrip("/"),
            llm_model=os.getenv("LLM_MODEL", cls.llm_model),
            llm_api_key=os.getenv("LLM_API_KEY", ""),
            llm_timeout_seconds=float(os.getenv("LLM_TIMEOUT_SECONDS", "90")),
            stt_model=os.getenv("STT_MODEL", cls.stt_model),
            stt_device=os.getenv("STT_DEVICE", cls.stt_device),
            stt_compute_type=os.getenv("STT_COMPUTE_TYPE", cls.stt_compute_type),
            stt_language=os.getenv("STT_LANGUAGE", ""),
            piper_model_path=os.getenv("PIPER_MODEL_PATH", ""),
            piper_model_path_ar=os.getenv("PIPER_MODEL_PATH_AR", ""),
            piper_model_path_en=os.getenv("PIPER_MODEL_PATH_EN", ""),
            piper_executable=os.getenv("PIPER_EXECUTABLE", "piper"),
        )

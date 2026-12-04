from pydantic import BaseSettings, root_validator

class Settings(BaseSettings):
    # Dedupe Hub
    dedupe_hub_live: bool
    dedupe_hub_name: str
    dedupe_hub_version: str
    # Similarity matching feature flags. Nothing reads them yet.
    #   scoring off, decision off: legacy only
    #   scoring on,  decision off: shadow
    #   scoring on,  decision on:  new path only
    #   scoring off, decision on:  invalid, the service refuses to start
    similarity_scoring_enabled: bool = False
    similarity_decision_enabled: bool = False
    # Kafka config
    bootstrap_servers: str
    security_protocol: str
    consumer_group_id: str
    consumer_client_id: str
    topic_dedupe_basic_name: str
    # Environment
    env: str
    instance_source: str = "os_hub"
    # Rollbar SS AT
    rollbar_server_side_access_token: str
    # Postgres
    postgres_host: str
    postgres_port: str
    postgres_user: str
    postgres_password: str
    postgres_db: str
    # Git
    git_commit: str

    @root_validator(skip_on_failure=True)
    def decision_requires_scoring(cls, values):
        if (values['similarity_decision_enabled']
                and not values['similarity_scoring_enabled']):
            raise ValueError(
                'Invalid configuration: SIMILARITY_DECISION_ENABLED is true '
                'but SIMILARITY_SCORING_ENABLED is false. Decisions cannot '
                'be enabled without scoring; enable SIMILARITY_SCORING_ENABLED '
                'or disable SIMILARITY_DECISION_ENABLED.'
            )
        return values

settings = Settings()

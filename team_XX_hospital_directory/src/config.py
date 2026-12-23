from pathlib import Path
import yaml


def load_config(config_path):
    config_path = Path(config_path)

    if not config_path.exists():
        raise FileNotFoundError(f"Config file not found: {config_path}")

    with config_path.open("r", encoding="utf-8") as file:
        config = yaml.safe_load(file)

    if not isinstance(config, dict):
        raise ValueError("config.yaml must contain a YAML dictionary.")

    return config


def validate_contact_email(config):
    email = config.get("project", {}).get("contact_email", "")
    if not email or "REPLACE_WITH" in email or "example.com" in email:
        raise ValueError(
            "Before making live requests, open config.yaml and replace "
            "contact_email with your team's real contact email. "
            "The project requires an identifying User-Agent."
        )
    return email

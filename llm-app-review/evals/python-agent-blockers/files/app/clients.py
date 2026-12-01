import boto3
from botocore.config import Config
bedrock = boto3.client("bedrock-runtime", config=Config(read_timeout=120, connect_timeout=5))

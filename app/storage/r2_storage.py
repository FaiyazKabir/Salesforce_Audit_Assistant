import os
from typing import Optional, Any
from pathlib import Path

from app.config import settings
from app.core.logging import logger

try:
    import boto3
    from botocore.config import Config
    BOTO3_AVAILABLE = True
except ImportError:
    BOTO3_AVAILABLE = False


class R2StorageProvider:
    """
    Cloudflare R2 (S3-compatible) Object Storage Provider.
    Handles uploading, downloading, and presigned URL generation for audit reports (.md and .pdf).
    """

    def __init__(self):
        endpoint_url = getattr(settings, "r2_endpoint_url", "") or os.environ.get("R2_ENDPOINT_URL", "")
        bucket_name = getattr(settings, "r2_bucket_name", "") or os.environ.get("R2_BUCKET_NAME", "salesforce-audit-assistant")
        access_key_id = getattr(settings, "r2_access_key_id", "") or os.environ.get("R2_ACCESS_KEY_ID", "")
        secret_access_key = getattr(settings, "r2_secret_access_key", "") or os.environ.get("R2_SECRET_ACCESS_KEY", "")

        self.bucket_name = bucket_name

        if not BOTO3_AVAILABLE:
            logger.warning("boto3 package not installed. Cloudflare R2 storage is disabled.")
            return

        if endpoint_url and access_key_id and secret_access_key:
            try:
                self.client = boto3.client(
                    "s3",
                    endpoint_url=endpoint_url,
                    aws_access_key_id=access_key_id,
                    aws_secret_access_key=secret_access_key,
                    region_name="auto",
                    config=Config(s3={"addressing_style": "path"})
                )
                self.enabled = True
                logger.info(f"Cloudflare R2 Storage initialized for bucket '{self.bucket_name}'.")
            except Exception as e:
                logger.error(f"Failed to initialize Cloudflare R2 client: {e}")

        else:
            logger.info("Cloudflare R2 credentials incomplete in environment. R2 storage disabled.")

    def upload_file(self, local_file_path: str, object_key: str, content_type: str = "text/markdown") -> Optional[str]:
        """
        Upload a local file to Cloudflare R2 bucket.
        Returns the object key or public/presigned URL if successful.
        """
        if not self.enabled or not self.client:
            return None

        try:
            path = Path(local_file_path)
            if not path.exists():
                logger.warning(f"File not found for R2 upload: {local_file_path}")
                return None

            self.client.upload_file(
                Filename=str(path),
                Bucket=self.bucket_name,
                Key=object_key,
                ExtraArgs={"ContentType": content_type}
            )
            logger.info(f"Successfully uploaded '{local_file_path}' to R2 bucket key '{object_key}'.")
            return object_key
        except Exception as e:
            logger.error(f"Failed to upload file to Cloudflare R2 ({object_key}): {e}")
            return None

    def upload_content(self, content: Any, object_key: str, content_type: str = "text/markdown") -> Optional[str]:
        """
        Upload text/string or bytes content directly to Cloudflare R2 bucket.
        """
        if not self.enabled or not self.client:
            return None

        try:
            body_bytes = content if isinstance(content, bytes) else str(content).encode("utf-8")
            self.client.put_object(
                Bucket=self.bucket_name,
                Key=object_key,
                Body=body_bytes,
                ContentType=content_type
            )
            logger.info(f"Successfully uploaded content to R2 bucket key '{object_key}'.")
            return object_key
        except Exception as e:
            logger.error(f"Failed to upload content to Cloudflare R2 ({object_key}): {e}")
            return None


    def download_content(self, object_key: str) -> Optional[str]:
        """
        Download string content from Cloudflare R2 bucket by object key.
        """
        if not self.enabled or not self.client:
            return None

        try:
            response = self.client.get_object(Bucket=self.bucket_name, Key=object_key)
            body = response["Body"].read().decode("utf-8")
            return body
        except Exception as e:
            logger.error(f"Failed to download object '{object_key}' from R2: {e}")
            return None

    def generate_presigned_url(self, object_key: str, expiration: int = 3600) -> Optional[str]:
        """
        Generate a temporary presigned URL for downloading a file directly from R2.
        """
        if not self.enabled or not self.client:
            return None

        try:
            url = self.client.generate_presigned_url(
                "get_object",
                Params={"Bucket": self.bucket_name, "Key": object_key},
                ExpiresIn=expiration
            )
            return url
        except Exception as e:
            logger.error(f"Failed to generate presigned URL for '{object_key}': {e}")
            return None


r2_storage = R2StorageProvider()

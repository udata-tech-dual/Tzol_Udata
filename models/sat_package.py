from sqlalchemy import Column, String, Integer, DateTime, Text, ForeignKey
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func
import uuid
from db.session import Base

class SATPackage(Base):
    __tablename__ = "sat_packages"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    request_id = Column(UUID(as_uuid=True), ForeignKey("sat_requests.id"), nullable=False)
    sat_package_id = Column(String(100), nullable=False)
    status = Column(String(20), default='PENDING')
    zip_storage_path = Column(Text)
    cfdi_count = Column(Integer, default=0)
    processed_at = Column(DateTime(timezone=True))
    created_at = Column(DateTime(timezone=True), server_default=func.now())
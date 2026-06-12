from sqlalchemy import Column, String, Integer, DateTime, Text, Date
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func
import uuid
from db.session import Base

class SATRequest(Base):
    __tablename__ = "sat_requests"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), nullable=False)
    sat_request_id = Column(String(100))
    status = Column(String(30), nullable=False, default='PENDING')
    request_type = Column(String(20), default='CFDI')
    date_from = Column(Date, nullable=False)
    date_to = Column(Date, nullable=False)
    rfc_emisor = Column(String(13))
    total_packages = Column(Integer, default=0)
    error_message = Column(Text)
    requested_at = Column(DateTime(timezone=True))
    completed_at = Column(DateTime(timezone=True))
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
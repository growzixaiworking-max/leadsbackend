from sqlalchemy import Column, Integer, String, Float, DateTime
from database import Base
import datetime

class Lead(Base):
    __tablename__ = "leads"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, index=True)
    phone = Column(String)
    website = Column(String)
    address = Column(String)
    email = Column(String)
    category = Column(String)
    rating = Column(Float)
    reviews_count = Column(Integer)
    place_id = Column(String, unique=True)
    verification_status = Column(String, default="Unverified")
    quality_score = Column(String, default="Medium")
    pipeline_status = Column(String, default="New")
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

from sqlalchemy import TIMESTAMP, BigInteger, Boolean, CheckConstraint, Column, String, Text, text

from database import Base


class Voter(Base):
    __tablename__ = "vote"

    voter_id = Column(BigInteger, primary_key=True, nullable=False)
    name = Column(String, unique=True, nullable=False)
    password = Column(String, nullable=False)
    status = Column(Boolean, default=False)
    time = Column(TIMESTAMP(timezone=True), nullable=False, server_default=text("CURRENT_TIMESTAMP"))
    voted_party = Column(String, nullable=True)
    # 128-number face encoding stored as JSON text, captured from the voter's browser camera
    face_encoding = Column(Text, nullable=True)

    __table_args__ = (
        CheckConstraint("voted_party IS NOT NULL OR status = false", name="valid_voting_constraint"),
    )

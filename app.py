import os
import io
from datetime import datetime, date
from typing import Optional, List
from fastapi import FastAPI, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
from sqlalchemy import create_engine, Column, Integer, String, Float, DateTime, Date
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, Session

# ReportLab imports for PDF Generation
from reportlab.lib.pagesizes import letter, landscape
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle

# -----------------------------------------------------------------------------
# 1. Database Setup
# -----------------------------------------------------------------------------
DATABASE_URL = "sqlite:///./ca_register_v2.db"
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

# --- Incoming Table ---
class IncomingLog(Base):
    __tablename__ = "incoming_logs"
    id = Column(Integer, primary_key=True, index=True)
    timestamp = Column(DateTime, default=datetime.now)
    entry_type = Column(String, default="Document")
    client_name = Column(String)
    client_code = Column(String, nullable=True)
    description = Column(String)
    mode_of_receipt = Column(String)
    received_by = Column(String)
    delivered_by = Column(String, nullable=True)
    storage_location = Column(String)
    status = Column(String, default="Pending")

# --- Outgoing Table ---
class OutgoingLog(Base):
    __tablename__ = "outgoing_logs"
    id = Column(Integer, primary_key=True, index=True)
    timestamp = Column(DateTime, default=datetime.now)
    client_name = Column(String)
    client_code = Column(String, nullable=True)
    description = Column(String)
    mode_of_dispatch = Column(String) # Courier, Hand Delivery, Email
    tracking_no = Column(String, nullable=True) # AWB / Speed Post No.
    dispatched_by = Column(String) # Staff Name
    receiver_name = Column(String, nullable=True)
    status = Column(String, default="Dispatched") # Dispatched, Delivered, Returned

# --- DSC Vault Table ---
class DSCVault(Base):
    __tablename__ = "dsc_vault"
    id = Column(Integer, primary_key=True, index=True)
    client_name = Column(String)
    pan_no = Column(String, nullable=True)
    dsc_owner_name = Column(String)
    expiry_date = Column(String, nullable=True) # YYYY-MM-DD
    pin_password = Column(String, nullable=True) # Optional storage
    location_box = Column(String) # e.g. Box 3 / Drawer B
    status = Column(String, default="In Office") # In Office, Handed to Client, Expired
    handed_over_to = Column(String, nullable=True)

# --- Expense Reimbursement Table ---
class ExpenseReimbursement(Base):
    __tablename__ = "expense_reimbursements"
    id = Column(Integer, primary_key=True, index=True)
    date = Column(DateTime, default=datetime.now)
    staff_name = Column(String)
    client_name = Column(String)
    category = Column(String) # Conveyance, Filing Fee, Courier, Stationery
    amount = Column(Float)
    description = Column(String)
    status = Column(String, default="Pending") # Pending, Approved, Reimbursed

Base.metadata.create_all(bind=engine)

# -----------------------------------------------------------------------------
# 2. Pydantic Schemas
# -----------------------------------------------------------------------------
# Incoming
class IncomingLogCreate(BaseModel):
    entry_type: str
    client_name: str
    client_code: Optional[str] = ""
    description: str
    mode_of_receipt: str
    received_by: str
    delivered_by: Optional[str] = ""
    storage_location: str
    status: str = "Pending"

class IncomingLogResponse(IncomingLogCreate):
    id: int
    timestamp: datetime
    class Config: from_attributes = True

# Outgoing
class OutgoingLogCreate(BaseModel):
    client_name: str
    client_code: Optional[str] = ""
    description: str
    mode_of_dispatch: str
    tracking_no: Optional[str] = ""
    dispatched_by: str
    receiver_name: Optional[str] = ""
    status: str = "Dispatched"

class OutgoingLogResponse(OutgoingLogCreate):
    id: int
    timestamp: datetime
    class Config: from_attributes = True

# DSC Vault
class DSCCreate(BaseModel):
    client_name: str
    pan_no: Optional[str] = ""
    dsc_owner_name: str
    expiry_date: Optional[str] = ""
    pin_password: Optional[str] = ""
    location_box: str
    status: str = "In Office"
    handed_over_to: Optional[str] = ""

class DSCResponse(DSCCreate):
    id: int
    class Config: from_attributes = True

# Expense Reimbursement
class ExpenseCreate(BaseModel):
    staff_name: str
    client_name: str
    category: str
    amount: float
    description: str
    status: str = "Pending"

class ExpenseResponse(ExpenseCreate):
    id: int
    date: datetime
    class Config: from_attributes = True

# -----------------------------------------------------------------------------
# 3. FastAPI Initialization
# -----------------------------------------------------------------------------
app = FastAPI(title="AVKAS & Co. Management Register")

if not os.path.exists("static"): os.makedirs("static")
if not os.path.exists("templates"): os.makedirs("templates")

app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")

def get_db():
    db = SessionLocal()
    try: yield db
    finally: db.close()

@app.get("/")
def read_root(request: Request):
    return templates.TemplateResponse(request=request, name="index.html")

# -----------------------------------------------------------------------------
# 4. API Endpoints
# -----------------------------------------------------------------------------

# --- INCOMING ROUTES ---
@app.get("/api/incoming", response_model=List[IncomingLogResponse])
def get_incoming(db: Session = Depends(get_db)):
    return db.query(IncomingLog).order_by(IncomingLog.id.desc()).all()

@app.post("/api/incoming", response_model=IncomingLogResponse)
def create_incoming(log: IncomingLogCreate, db: Session = Depends(get_db)):
    db_log = IncomingLog(**log.dict())
    db.add(db_log); db.commit(); db.refresh(db_log)
    return db_log

@app.put("/api/incoming/{id}", response_model=IncomingLogResponse)
def update_incoming(id: int, log: IncomingLogCreate, db: Session = Depends(get_db)):
    db_log = db.query(IncomingLog).filter(IncomingLog.id == id).first()
    if not db_log: raise HTTPException(status_code=404, detail="Not found")
    for k, v in log.dict().items(): setattr(db_log, k, v)
    db.commit(); db.refresh(db_log)
    return db_log

@app.delete("/api/incoming/{id}")
def delete_incoming(id: int, db: Session = Depends(get_db)):
    db_log = db.query(IncomingLog).filter(IncomingLog.id == id).first()
    if not db_log: raise HTTPException(status_code=404, detail="Not found")
    db.delete(db_log); db.commit()
    return {"message": "Deleted"}

# --- OUTGOING ROUTES ---
@app.get("/api/outgoing", response_model=List[OutgoingLogResponse])
def get_outgoing(db: Session = Depends(get_db)):
    return db.query(OutgoingLog).order_by(OutgoingLog.id.desc()).all()

@app.post("/api/outgoing", response_model=OutgoingLogResponse)
def create_outgoing(log: OutgoingLogCreate, db: Session = Depends(get_db)):
    db_log = OutgoingLog(**log.dict())
    db.add(db_log); db.commit(); db.refresh(db_log)
    return db_log

@app.put("/api/outgoing/{id}", response_model=OutgoingLogResponse)
def update_outgoing(id: int, log: OutgoingLogCreate, db: Session = Depends(get_db)):
    db_log = db.query(OutgoingLog).filter(OutgoingLog.id == id).first()
    if not db_log: raise HTTPException(status_code=404, detail="Not found")
    for k, v in log.dict().items(): setattr(db_log, k, v)
    db.commit(); db.refresh(db_log)
    return db_log

@app.delete("/api/outgoing/{id}")
def delete_outgoing(id: int, db: Session = Depends(get_db)):
    db_log = db.query(OutgoingLog).filter(OutgoingLog.id == id).first()
    if not db_log: raise HTTPException(status_code=404, detail="Not found")
    db.delete(db_log); db.commit()
    return {"message": "Deleted"}

# --- DSC VAULT ROUTES ---
@app.get("/api/dsc", response_model=List[DSCResponse])
def get_dsc(db: Session = Depends(get_db)):
    return db.query(DSCVault).order_by(DSCVault.id.desc()).all()

@app.post("/api/dsc", response_model=DSCResponse)
def create_dsc(dsc: DSCCreate, db: Session = Depends(get_db)):
    db_dsc = DSCVault(**dsc.dict())
    db.add(db_dsc); db.commit(); db.refresh(db_dsc)
    return db_dsc

@app.put("/api/dsc/{id}", response_model=DSCResponse)
def update_dsc(id: int, dsc: DSCCreate, db: Session = Depends(get_db)):
    db_dsc = db.query(DSCVault).filter(DSCVault.id == id).first()
    if not db_dsc: raise HTTPException(status_code=404, detail="Not found")
    for k, v in dsc.dict().items(): setattr(db_dsc, k, v)
    db.commit(); db.refresh(db_dsc)
    return db_dsc

@app.delete("/api/dsc/{id}")
def delete_dsc(id: int, db: Session = Depends(get_db)):
    db_dsc = db.query(DSCVault).filter(DSCVault.id == id).first()
    if not db_dsc: raise HTTPException(status_code=404, detail="Not found")
    db.delete(db_dsc); db.commit()
    return {"message": "Deleted"}

# --- EXPENSE REIMBURSEMENT ROUTES ---
@app.get("/api/expense", response_model=List[ExpenseResponse])
def get_expenses(db: Session = Depends(get_db)):
    return db.query(ExpenseReimbursement).order_by(ExpenseReimbursement.id.desc()).all()

@app.post("/api/expense", response_model=ExpenseResponse)
def create_expense(expense: ExpenseCreate, db: Session = Depends(get_db)):
    db_exp = ExpenseReimbursement(**expense.dict())
    db.add(db_exp); db.commit(); db.refresh(db_exp)
    return db_exp

@app.put("/api/expense/{id}", response_model=ExpenseResponse)
def update_expense(id: int, expense: ExpenseCreate, db: Session = Depends(get_db)):
    db_exp = db.query(ExpenseReimbursement).filter(ExpenseReimbursement.id == id).first()
    if not db_exp: raise HTTPException(status_code=404, detail="Not found")
    for k, v in expense.dict().items(): setattr(db_exp, k, v)
    db.commit(); db.refresh(db_exp)
    return db_exp

@app.delete("/api/expense/{id}")
def delete_expense(id: int, db: Session = Depends(get_db)):
    db_exp = db.query(ExpenseReimbursement).filter(ExpenseReimbursement.id == id).first()
    if not db_exp: raise HTTPException(status_code=404, detail="Not found")
    db.delete(db_exp); db.commit()
    return {"message": "Deleted"}
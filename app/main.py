"""FinanzApp - API de movimientos (FastAPI).

Servicio interno: solo la WebApp lo consume por la red de Docker.
Cada petición debe traer:
  - X-API-Key:     clave compartida que autentica la comunicación entre servicios.
  - X-Usuario-Id:  id del usuario autenticado, que la WebApp toma de su sesión.
"""
import os
import time
from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import (Date, DateTime, ForeignKey, Integer, Numeric, String,
                        UniqueConstraint, create_engine, extract, select, text)
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import (DeclarativeBase, Mapped, Session, mapped_column,
                            relationship, sessionmaker)

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql+psycopg2://api:api@api-db:5432/finanzapp_api")
API_KEY = os.getenv("API_KEY", "cambia-esta-clave")

engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


# ----------------------------- Modelos -----------------------------
class Base(DeclarativeBase):
    pass


class Categoria(Base):
    __tablename__ = "categorias"
    id: Mapped[int] = mapped_column(primary_key=True)
    nombre: Mapped[str] = mapped_column(String(50))
    tipo: Mapped[str] = mapped_column(String(10))  # 'ingreso' | 'gasto'
    __table_args__ = (UniqueConstraint("nombre", "tipo"),)


class Movimiento(Base):
    __tablename__ = "movimientos"
    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(Integer, index=True)
    tipo: Mapped[str] = mapped_column(String(10))
    monto: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    categoria_id: Mapped[int] = mapped_column(ForeignKey("categorias.id"))
    fecha: Mapped[date] = mapped_column(Date)
    descripcion: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    creado_en: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    categoria: Mapped[Categoria] = relationship()


class Presupuesto(Base):
    """Tabla para CU-05 (próxima entrega)."""
    __tablename__ = "presupuestos"
    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(Integer, index=True)
    categoria_id: Mapped[int] = mapped_column(ForeignKey("categorias.id"))
    mes: Mapped[str] = mapped_column(String(7))  # 'AAAA-MM'
    limite: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    __table_args__ = (UniqueConstraint("usuario_id", "categoria_id", "mes"),)


CATEGORIAS_INICIALES = [
    ("Salario", "ingreso"), ("Trabajos extra", "ingreso"), ("Otros ingresos", "ingreso"),
    ("Comida", "gasto"), ("Transporte", "gasto"), ("Servicios", "gasto"),
    ("Vivienda", "gasto"), ("Salud", "gasto"), ("Educación", "gasto"),
    ("Entretenimiento", "gasto"), ("Otros gastos", "gasto"),
]


def init_db(intentos: int = 30) -> None:
    """Crea las tablas y carga las categorías; reintenta si la BD aún no está lista."""
    for i in range(intentos):
        try:
            with engine.connect() as c:
                c.execute(text("SELECT 1"))
            break
        except OperationalError:
            print(f"[api] Esperando la base de datos ({i + 1}/{intentos})...", flush=True)
            time.sleep(2)
    Base.metadata.create_all(engine)
    with SessionLocal() as s:
        if not s.scalar(select(Categoria.id).limit(1)):
            s.add_all(Categoria(nombre=n, tipo=t) for n, t in CATEGORIAS_INICIALES)
            s.commit()


# ----------------------------- Esquemas -----------------------------
class CategoriaOut(BaseModel):
    id: int
    nombre: str
    tipo: str
    model_config = {"from_attributes": True}


class MovimientoIn(BaseModel):
    tipo: Literal["ingreso", "gasto"]
    monto: Decimal = Field(gt=0, max_digits=10, decimal_places=2)
    categoria_id: int
    fecha: date
    descripcion: Optional[str] = Field(default=None, max_length=200)


class MovimientoOut(BaseModel):
    id: int
    usuario_id: int
    tipo: str
    monto: Decimal
    categoria_id: int
    categoria: str
    fecha: date
    descripcion: Optional[str]


def a_salida(m: Movimiento) -> MovimientoOut:
    return MovimientoOut(id=m.id, usuario_id=m.usuario_id, tipo=m.tipo, monto=m.monto,
                         categoria_id=m.categoria_id, categoria=m.categoria.nombre,
                         fecha=m.fecha, descripcion=m.descripcion)


# ----------------------------- Seguridad -----------------------------
def get_db():
    with SessionLocal() as s:
        yield s


def verificar_servicio(x_api_key: str = Header(...)) -> None:
    """La API key autentica a la WebApp (comunicación entre servicios)."""
    if x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="API key inválida")


def usuario_actual(x_usuario_id: int = Header(..., gt=0)) -> int:
    """Id del usuario autenticado; lo envía la WebApp desde su sesión."""
    return x_usuario_id


def movimiento_del_usuario(db: Session, mov_id: int, usuario_id: int) -> Movimiento:
    """Verifica que el registro pertenezca al usuario; si no, responde 404."""
    m = db.get(Movimiento, mov_id)
    if m is None or m.usuario_id != usuario_id:
        raise HTTPException(status_code=404, detail="Movimiento no encontrado")
    return m


def validar_categoria(db: Session, datos: MovimientoIn) -> None:
    cat = db.get(Categoria, datos.categoria_id)
    if cat is None or cat.tipo != datos.tipo:
        raise HTTPException(status_code=422, detail="La categoría no existe o no corresponde al tipo")


# ----------------------------- Endpoints -----------------------------
app = FastAPI(title="FinanzApp API", version="0.1.0",
              description="Servicio de movimientos, categorías y presupuestos de FinanzApp.")


@app.on_event("startup")
def al_iniciar():
    init_db()


@app.get("/health", tags=["sistema"])
def health():
    return {"estado": "ok"}


@app.get("/categorias", response_model=list[CategoriaOut], tags=["categorías"],
         dependencies=[Depends(verificar_servicio)])
def listar_categorias(tipo: Optional[Literal["ingreso", "gasto"]] = None, db: Session = Depends(get_db)):
    q = select(Categoria).order_by(Categoria.tipo, Categoria.nombre)
    if tipo:
        q = q.where(Categoria.tipo == tipo)
    return db.scalars(q).all()


@app.get("/movimientos", response_model=list[MovimientoOut], tags=["movimientos"],
         dependencies=[Depends(verificar_servicio)])
def listar_movimientos(mes: Optional[str] = Query(None, pattern=r"^\d{4}-\d{2}$"),
                       categoria_id: Optional[int] = None,
                       usuario_id: int = Depends(usuario_actual), db: Session = Depends(get_db)):
    q = select(Movimiento).where(Movimiento.usuario_id == usuario_id)
    if mes:
        anio, m = map(int, mes.split("-"))
        q = q.where(extract("year", Movimiento.fecha) == anio, extract("month", Movimiento.fecha) == m)
    if categoria_id:
        q = q.where(Movimiento.categoria_id == categoria_id)
    q = q.order_by(Movimiento.fecha.desc(), Movimiento.id.desc())
    return [a_salida(m) for m in db.scalars(q).all()]


@app.post("/movimientos", response_model=MovimientoOut, status_code=201, tags=["movimientos"],
          dependencies=[Depends(verificar_servicio)])
def crear_movimiento(datos: MovimientoIn, usuario_id: int = Depends(usuario_actual),
                     db: Session = Depends(get_db)):
    validar_categoria(db, datos)
    m = Movimiento(usuario_id=usuario_id, **datos.model_dump())
    db.add(m)
    db.commit()
    db.refresh(m)
    return a_salida(m)


@app.get("/movimientos/{mov_id}", response_model=MovimientoOut, tags=["movimientos"],
         dependencies=[Depends(verificar_servicio)])
def obtener_movimiento(mov_id: int, usuario_id: int = Depends(usuario_actual),
                       db: Session = Depends(get_db)):
    return a_salida(movimiento_del_usuario(db, mov_id, usuario_id))


@app.put("/movimientos/{mov_id}", response_model=MovimientoOut, tags=["movimientos"],
         dependencies=[Depends(verificar_servicio)])
def editar_movimiento(mov_id: int, datos: MovimientoIn, usuario_id: int = Depends(usuario_actual),
                      db: Session = Depends(get_db)):
    m = movimiento_del_usuario(db, mov_id, usuario_id)
    validar_categoria(db, datos)
    for campo, valor in datos.model_dump().items():
        setattr(m, campo, valor)
    db.commit()
    db.refresh(m)
    return a_salida(m)


@app.delete("/movimientos/{mov_id}", status_code=204, tags=["movimientos"],
            dependencies=[Depends(verificar_servicio)])
def eliminar_movimiento(mov_id: int, usuario_id: int = Depends(usuario_actual),
                        db: Session = Depends(get_db)):
    m = movimiento_del_usuario(db, mov_id, usuario_id)
    db.delete(m)
    db.commit()

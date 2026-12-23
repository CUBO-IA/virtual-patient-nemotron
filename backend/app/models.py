from typing import Literal

from pydantic import BaseModel, Field, field_validator


class VistaIn(BaseModel):
    """Prueba A/B de la vista de consulta (experimento.py). `participante` es un código al azar del navegador."""
    vista: Literal["clasica", "escritorio"]
    participante: str = Field(pattern=r"^[0-9a-f-]{16,40}$")


class ExperimentoIn(BaseModel):
    cambio: bool = False  # cambió de vista a mitad de la consulta
    zona: bool = False  # tocó una parte del cuerpo
    opinion: int | None = Field(default=None, ge=1, le=5)


class SessionCreateIn(BaseModel):
    nivel: int | None = None
    caso_id: str | None = None
    modo: str = "consulta"
    asignacion_id: str | None = Field(default=None, max_length=64)  # empezar una tarea o examen del docente
    experimento: VistaIn | None = None  # solo se usa con AB_VISTA=true


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=1000)


class PruebasRequestIn(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=5)


class MedicamentoPlanIn(BaseModel):
    id: str
    dosis: str | None = None
    frecuencia: str | None = None
    duracion: str | None = None


class PlanTratamientoIn(BaseModel):
    disposicion: str
    medicamentos: list[MedicamentoPlanIn] = Field(default_factory=list)
    sin_tratamiento_farmacologico: bool = False
    indicaciones: list[str] = Field(default_factory=list)
    control_dias: int | None = Field(default=None, ge=1, le=14)


class ExplicarIn(BaseModel):
    tipo: str = Field(min_length=1, max_length=20)
    id: str = Field(min_length=1, max_length=80)


class FinishIn(BaseModel):
    # Con strip antes de validar: «   » cuenta como vacío (422) en vez de gastar la consulta con un diagnóstico en blanco.
    diagnostico_estudiante: str = Field(min_length=1, max_length=500)

    @field_validator("diagnostico_estudiante")
    @classmethod
    def _no_vacio(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Escribe un diagnóstico.")
        return v
    diferenciales: list[str] | None = None
    plan: PlanTratamientoIn | None = None


class TriajeIn(BaseModel):
    prioridad: str
    accion: str

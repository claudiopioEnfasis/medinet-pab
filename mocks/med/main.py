"""MED ficticio, Grupo 8. Sin lógica de disponibilidad: pertenece a PAB."""
from fastapi import Depends, HTTPException
from app.schemas import MedicalStaffOut
from mocks.common import mock_app, service_auth

app = mock_app("MED")
STAFF = [MedicalStaffOut(id=800000 + i, reference=f"EVA04-M{i:02d}",
                         full_name=f"Profesional FICTICIO {i:02d}",
                         specialty="Cirugía general" if i % 2 else "Anestesiología") for i in range(1, 11)]


@app.get("/medical-staff", response_model=list[MedicalStaffOut], dependencies=[Depends(service_auth)])
def staff():
    return STAFF


@app.get("/medical-staff/{identifier}", response_model=MedicalStaffOut, dependencies=[Depends(service_auth)])
def member(identifier: int):
    for item in STAFF:
        if item.id == identifier:
            return item
    raise HTTPException(404, "Profesional ficticio inexistente")

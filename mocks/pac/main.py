"""PAC ficticio, Grupo 6. IDs estables, sin RUN ni datos clínicos."""
from fastapi import Depends, HTTPException
from app.schemas import PatientOut
from mocks.common import mock_app, service_auth

app = mock_app("PAC")
PATIENTS = [PatientOut(id=600000 + i, reference=f"EVA04-P{i:02d}",
                       full_name=f"Paciente FICTICIO {i:02d}") for i in range(1, 16)]


@app.get("/patients", response_model=list[PatientOut], dependencies=[Depends(service_auth)])
def patients():
    return PATIENTS


@app.get("/patients/{identifier}", response_model=PatientOut, dependencies=[Depends(service_auth)])
def patient(identifier: int):
    for item in PATIENTS:
        if item.id == identifier:
            return item
    raise HTTPException(404, "Paciente ficticio inexistente")

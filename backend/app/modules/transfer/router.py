import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_async_session
from app.modules.auth.dependencies import CsrfProtectedSession, CurrentUser
from app.modules.transaction.schemas import TransactionResponse
from app.modules.transfer.schemas import TransferCreate, TransferLink, TransferResponse, TransferUpdate
from app.modules.transfer.service import TransferError, TransferService

router = APIRouter(prefix="/transfers", tags=["transfers"])


def get_service(db: Annotated[AsyncSession, Depends(get_async_session)]) -> TransferService:
    return TransferService(db)


Service = Annotated[TransferService, Depends(get_service)]


async def run(operation):
    try:
        return await operation
    except TransferError as error:
        raise HTTPException(error.status, str(error)) from None


@router.get("/candidates", response_model=list[TransactionResponse])
async def candidates(transaction_id: uuid.UUID, user: CurrentUser, service: Service):
    return await run(service.candidates(user.id, transaction_id))


@router.post("/link", response_model=TransferResponse, status_code=201)
async def link(payload: TransferLink, auth: CsrfProtectedSession, service: Service):
    return await run(service.link(auth.user.id, payload))


@router.post("", response_model=TransferResponse, status_code=201)
async def create(payload: TransferCreate, auth: CsrfProtectedSession, service: Service):
    return await run(service.create(auth.user.id, payload))


@router.get("/{transfer_id}", response_model=TransferResponse)
async def get(transfer_id: uuid.UUID, user: CurrentUser, service: Service):
    return await run(service.get(user.id, transfer_id))


@router.patch("/{transfer_id}", response_model=TransferResponse)
async def update(transfer_id: uuid.UUID, payload: TransferUpdate, auth: CsrfProtectedSession, service: Service):
    return await run(service.update(auth.user.id, transfer_id, payload))


@router.delete("/{transfer_id}", status_code=204, response_class=Response)
async def delete(transfer_id: uuid.UUID, auth: CsrfProtectedSession, service: Service) -> Response:
    await run(service.delete(auth.user.id, transfer_id))
    return Response(status_code=204)

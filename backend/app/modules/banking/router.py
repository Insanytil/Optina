import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_async_session
from app.modules.auth.dependencies import CsrfProtectedSession, CurrentUser
from app.modules.banking.client import BankApiError
from app.modules.banking.schemas import (Aspsp, BankAccountResponse, BankConnectionResponse, CompleteConnection,
                                         InboxItem, LinkAccount, MergeRequest, RedirectResponse, RuleResponse,
                                         RuleWrite, StartConnection, SyncRequest, SyncResult)
from app.modules.banking.service import BankingError, BankingService
from app.modules.transaction.schemas import TransactionResponse

router = APIRouter(prefix="/banking", tags=["banking"])


def get_service(db: Annotated[AsyncSession, Depends(get_async_session)]):
    return BankingService(db)


Service = Annotated[BankingService, Depends(get_service)]


async def run(service: BankingService, operation):
    try:
        return await operation
    except BankingError as error:
        await service.db.rollback()
        raise HTTPException(error.status, str(error)) from None
    except BankApiError as error:
        await service.db.rollback()
        # The bank's own message helps in sandbox; never forward its status as ours.
        raise HTTPException(502 if error.status >= 500 else 400, f"La banque a refusé la demande : {error}") from None
    except (IntegrityError, DataError):
        await service.db.rollback()
        raise HTTPException(409, "Une référence a changé. Rechargez la page.") from None


@router.get("/aspsps", response_model=list[Aspsp])
async def list_banks(user: CurrentUser, service: Service, country: Annotated[str, Query(pattern=r"^[A-Z]{2}$")] = "BE"):
    return await run(service, service.aspsps(country))


@router.get("/connections", response_model=list[BankConnectionResponse])
async def list_connections(user: CurrentUser, service: Service):
    return await service.connections(user.id)


@router.post("/connections", response_model=RedirectResponse)
async def start_connection(payload: StartConnection, auth: CsrfProtectedSession, service: Service):
    return RedirectResponse(url=await run(service, service.start(auth.user.id, payload.aspsp_name, payload.country)))


@router.post("/connections/complete", response_model=BankConnectionResponse)
async def complete_connection(payload: CompleteConnection, auth: CsrfProtectedSession, service: Service):
    return await run(service, service.complete(auth.user.id, payload.code, payload.state))


@router.post("/connections/{connection_id}/renew", response_model=RedirectResponse)
async def renew_connection(connection_id: uuid.UUID, auth: CsrfProtectedSession, service: Service):
    return RedirectResponse(url=await run(service, service.start(auth.user.id, "", "", connection_id)))


@router.delete("/connections/{connection_id}", status_code=204)
async def delete_connection(connection_id: uuid.UUID, auth: CsrfProtectedSession, service: Service):
    await run(service, service.remove(auth.user.id, connection_id))
    return Response(status_code=204)


@router.put("/accounts/{account_id}/link", response_model=BankAccountResponse)
async def link_account(account_id: uuid.UUID, payload: LinkAccount, auth: CsrfProtectedSession, service: Service):
    return await run(service, service.link(auth.user.id, account_id, payload))


@router.delete("/accounts/{account_id}/link", response_model=BankAccountResponse)
async def unlink_account(account_id: uuid.UUID, auth: CsrfProtectedSession, service: Service):
    return await run(service, service.unlink(auth.user.id, account_id))


@router.post("/accounts/{account_id}/adjust", response_model=TransactionResponse)
async def adjust_account(account_id: uuid.UUID, auth: CsrfProtectedSession, service: Service):
    return await run(service, service.adjust(auth.user.id, account_id))


@router.post("/sync", response_model=SyncResult)
async def sync(payload: SyncRequest, auth: CsrfProtectedSession, service: Service):
    return await run(service, service.sync(auth.user.id, payload.force, payload.account_id))


@router.get("/inbox", response_model=list[InboxItem])
async def inbox(user: CurrentUser, service: Service, wallet_id: uuid.UUID | None = None):
    return await service.inbox(user.id, wallet_id)


@router.post("/transactions/{transaction_id}/merge", response_model=TransactionResponse)
async def merge(transaction_id: uuid.UUID, payload: MergeRequest, auth: CsrfProtectedSession, service: Service):
    return await run(service, service.merge(auth.user.id, transaction_id, payload.into))


@router.post("/transactions/{transaction_id}/keep", response_model=TransactionResponse)
async def keep(transaction_id: uuid.UUID, auth: CsrfProtectedSession, service: Service):
    return await run(service, service.keep(auth.user.id, transaction_id))


@router.get("/rules", response_model=list[RuleResponse])
async def list_rules(user: CurrentUser, service: Service):
    return await service.rules(user.id)


@router.post("/rules", response_model=RuleResponse, status_code=201)
async def add_rule(payload: RuleWrite, auth: CsrfProtectedSession, service: Service):
    return await run(service, service.add_rule(auth.user.id, payload.pattern, payload.category_id))


@router.delete("/rules/{rule_id}", status_code=204)
async def delete_rule(rule_id: uuid.UUID, auth: CsrfProtectedSession, service: Service):
    await service.delete_rule(auth.user.id, rule_id)
    return Response(status_code=204)

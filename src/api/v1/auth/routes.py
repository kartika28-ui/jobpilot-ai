from fastapi import APIRouter, Request, status

from src.api.shared.auth import Public
from src.api.v1.auth.schemas import LoginRequest, RegisterRequest, TokenResponse
from src.repositories.audit_logs import AuditLogRepository
from src.repositories.candidates import CandidateRepository
from src.services.audit.service import AuditService
from src.services.auth.service import AuthService

router = APIRouter(prefix="/v1/auth", tags=["auth"])


def _auth_service(request: Request) -> AuthService:
    container = request.app.state.container
    repository = CandidateRepository(container.mongo.database)
    audit_service = AuditService(AuditLogRepository(container.mongo.database))
    return AuthService(
        repository, container.settings.auth, container.login_rate_limiter, audit_service
    )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register(body: RegisterRequest, request: Request, _public: Public) -> TokenResponse:
    token = await _auth_service(request).register(
        email=body.email, password=body.password, request_id=request.state.request_id
    )
    return TokenResponse(access_token=token)


@router.post("/login", response_model=TokenResponse)
async def login(body: LoginRequest, request: Request, _public: Public) -> TokenResponse:
    token = await _auth_service(request).login(
        email=body.email, password=body.password, request_id=request.state.request_id
    )
    return TokenResponse(access_token=token)

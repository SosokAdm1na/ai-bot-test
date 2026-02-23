from aiogram import Router

from .common import router as common_router
from .menu import router as menu_router
from .chat import router as chat_router
from .image import router as image_router
from .hr import router as hr_router
from .admin import router as admin_router


def get_root_router() -> Router:
    r = Router()
    r.include_router(common_router)
    r.include_router(menu_router)
    r.include_router(admin_router)
    r.include_router(chat_router)
    r.include_router(image_router)
    r.include_router(hr_router)
    return r
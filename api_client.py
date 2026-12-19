import httpx
import os
import logging
from typing import Dict, Any, List, Optional
from dotenv import load_dotenv

load_dotenv()

API_TOKEN = os.getenv("API_TOKEN", "")
logger = logging.getLogger(__name__)

class TokenExpiredError(Exception):
    """Вызывается, когда API возвращает 401 или 403 (токен устарел)."""
    pass

class APIClient:
    """
    Клиент для взаимодействия с реальным API образовательной платформы 100points.ru.
    """
    def __init__(self, base_url: str = "https://api.100points.ru/api", api_token: str = API_TOKEN):
        self.base_url = base_url
        self.api_token = api_token

    def _get_headers(self) -> Dict[str, str]:
        token = os.getenv("API_TOKEN", self.api_token)
        return {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
            "Origin": "https://lk.100points.ru",
            "Referer": "https://lk.100points.ru/",
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        }

    async def _request(self, method: str, endpoint: str, params: Optional[Dict[str, Any]] = None) -> Any:
        url = f"{self.base_url}/{endpoint.lstrip('/')}"
        headers = self._get_headers()
        
        async with httpx.AsyncClient(timeout=15.0) as client:
            try:
                response = await client.request(method, url, headers=headers, params=params)
                
                if response.status_code in (401, 403):
                    logger.warning("Получен статус %s от API. Токен устарел или недействителен.", response.status_code)
                    raise TokenExpiredError("API token expired or unauthorized")
                
                response.raise_for_status()
                return response.json()
            except httpx.HTTPStatusError as e:
                logger.error("HTTP ошибка при запросе %s: %s", url, e)
                raise
            except httpx.RequestError as e:
                logger.error("Ошибка соединения при запросе %s: %s", url, e)
                raise

    async def get_today_homeworks(self) -> List[Dict[str, Any]]:
        """Запрос горящих домашних заданий на сегодня (/student/dashboard/today_homeworks)"""
        data = await self._request("GET", "student/dashboard/today_homeworks")
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            return data.get("data", [])
        return []

    async def get_schedule(self) -> List[Dict[str, Any]]:
        """Запрос расписания и дедлайнов (/student/schedule)"""
        data = await self._request("GET", "student/schedule")
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            return data.get("data", [])
        return []

    async def get_lesson_detail(self, lesson_id: int) -> Optional[Dict[str, Any]]:
        """Запрос подробной информации по уроку (/student/lessons/{lesson_id})"""
        try:
            return await self._request("GET", f"student/lessons/{lesson_id}")
        except Exception as e:
            logger.debug("Не удалось получить детали урока %s: %s", lesson_id, e)
            return None

    async def get_homework_detail(self, homework_id: int) -> Optional[Dict[str, Any]]:
        """Запрос подробной информации по ДЗ (/student/homeworks/{homework_id})"""
        try:
            return await self._request("GET", f"student/homeworks/{homework_id}")
        except Exception as e:
            logger.debug("Не удалось получить детали ДЗ %s: %s", homework_id, e)
            return None

    async def get_my_courses(self, allowed_types: Optional[tuple] = None) -> List[Dict[str, Any]]:
        """
        Запрос списка всех курсов с пагинацией (page=1..last_page), фильтрация и получение жизней (lives).

        allowed_types — кортеж разрешённых типов курсов (например, ("annual", "additional")).
        Если задан, user/info (lives) запрашивается только для прошедших фильтр курсов.
        """
        allowed = tuple(t.lower() for t in allowed_types) if allowed_types else ("annual", "additional")

        params = {"page": 1, "per_page": 50, "not_hidden": 1, "is_favorite": 0}
        data = await self._request("GET", "student/courses/my", params=params)
        
        all_courses = []
        last_page = 1
        if isinstance(data, dict):
            all_courses = data.get("data", [])
            last_page = data.get("last_page", 1)
        elif isinstance(data, list):
            all_courses = data

        # Подтягиваем остальные страницы если их больше одной
        for page_num in range(2, last_page + 1):
            page_params = {"page": page_num, "per_page": 50, "not_hidden": 1, "is_favorite": 0}
            page_data = await self._request("GET", "student/courses/my", params=page_params)
            if isinstance(page_data, dict):
                all_courses.extend(page_data.get("data", []))
            elif isinstance(page_data, list):
                all_courses.extend(page_data)

        # Оставляем только платные/годовые курсы (annual) и дополнительные спецкурсы (additional).
        # Полностью исключаем бесплатные курсы/интенсивы (free) и летние школы (summer_school),
        # а также страхово отсекаем бесплатные интенсивы по названию.
        filtered_courses = []
        for course in all_courses:
            course_type = (course.get("type") or "").strip().lower()
            title = (course.get("title") or "").lower()
            if course_type not in allowed:
                # free / summer_school / любые прочие типы не показываем
                continue
            if "бесплатн" in title or "летняя школа" in title:
                continue
            filtered_courses.append(course)

        # Для каждого актуального курса запрашиваем user/info чтобы получить реальные жизни (lives)
        for course in filtered_courses:
            course_id = course.get("id")
            if course_id:
                try:
                    user_info = await self._request("GET", f"student/courses/{course_id}/user/info")
                    if isinstance(user_info, dict):
                        course["user_info"] = user_info
                        if "lives" in user_info:
                            course["lives"] = user_info["lives"]
                except Exception as e:
                    logger.debug("Не удалось получить user/info для курса %s: %s", course_id, e)
                    
        return filtered_courses

api_client = APIClient()

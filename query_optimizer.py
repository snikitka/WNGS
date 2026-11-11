from sqlalchemy.orm import joinedload, selectinload
from models import User, AnketaResponse, SecondAnketaResponse, ThirdAnketaResponse, FourthAnketaResponse


class QueryOptimizer:
    """Оптимизатор запросов для решения проблемы N+1"""

    @staticmethod
    def get_users_with_relations(user_ids=None):
        """Получает пользователей с предзагрузкой всех отношений"""
        query = User.query.options(
            joinedload(User.anketa_responses),
            joinedload(User.second_anketa_responses),
            joinedload(User.third_anketa_responses),
            joinedload(User.fourth_anketa_responses)
        )

        if user_ids:
            query = query.filter(User.id.in_(user_ids))

        return query.all()

    @staticmethod
    def get_admin_users_list():
        """Оптимизированный запрос для списка пользователей в админке"""
        # Вместо User.query.all() который вызывает N+1
        users = User.query.options(
            selectinload(User.anketa_responses),
            selectinload(User.second_anketa_responses),
            selectinload(User.third_anketa_responses)
        ).order_by(User.created_at.desc()).all()

        return users

    @staticmethod
    def get_user_detail_optimized(user_id):
        """Оптимизированный запрос для детальной страницы пользователя"""
        user = User.query.options(
            joinedload(User.anketa_responses),
            joinedload(User.second_anketa_responses),
            joinedload(User.third_anketa_responses),
            joinedload(User.fourth_anketa_responses),
            joinedload(User.user_logs)
        ).filter(User.id == user_id).first()

        return user


query_optimizer = QueryOptimizer()
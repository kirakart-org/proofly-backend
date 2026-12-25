from database import Base, engine
from admin.models import AdminUser, AdminSession  # noqa: F401


def main():
    Base.metadata.create_all(bind=engine, tables=[AdminUser.__table__, AdminSession.__table__])
    print("Prooflynk admin tables are ready.")


if __name__ == "__main__":
    main()

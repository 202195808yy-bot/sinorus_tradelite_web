from django.contrib.auth.models import AbstractUser
from django.db import models


class Role(models.Model):
    class Code(models.TextChoices):
        BUYER = "buyer", "Покупатель / 采购商"
        SUPPLIER = "supplier", "Поставщик / 供应商"
        LOGISTICS = "logistics", "Логистический оператор / 物流服务商"
        CUSTOMS = "customs", "Таможенный представитель / 报关代理"
        FINANCE = "finance", "Финансовый специалист / 财务专员"
        ADMIN = "admin", "Администратор платформы / 平台管理员"

    code = models.CharField(max_length=32, unique=True, choices=Code.choices)
    name_ru = models.CharField(max_length=64)
    name_cn = models.CharField(max_length=64)

    class Meta:
        db_table = "roles"
        verbose_name = "Роль"
        verbose_name_plural = "Роли"

    def __str__(self):
        return f"{self.code} ({self.name_ru})"


class Company(models.Model):
    class Country(models.TextChoices):
        RU = "RU", "Россия / 俄罗斯"
        CN = "CN", "Китай / 中国"

    name_ru = models.CharField(max_length=200)
    name_cn = models.CharField(max_length=200)
    inn = models.CharField(max_length=12, unique=True, null=True, blank=True)
    country = models.CharField(max_length=2, choices=Country.choices)
    address = models.TextField(blank=True)
    verified_at = models.DateTimeField(null=True, blank=True)
    rejected_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "companies"
        indexes = [models.Index(fields=["country", "verified_at"])]
        verbose_name = "Компания"
        verbose_name_plural = "Компании"

    def __str__(self):
        return f"{self.name_ru} ({self.country})"


class User(AbstractUser):
    class Locale(models.TextChoices):
        RU = "ru-RU", "Русский"
        ZH = "zh-CN", "中文"
        EN = "en-US", "English"

    full_name = models.CharField(max_length=150)
    phone = models.CharField(max_length=20, blank=True)
    role = models.ForeignKey(Role, on_delete=models.PROTECT, related_name="users", null=True, blank=True)
    company = models.ForeignKey(Company, on_delete=models.PROTECT, related_name="employees", null=True, blank=True)
    locale = models.CharField(max_length=5, choices=Locale.choices, default=Locale.RU)

    class Meta:
        db_table = "users"
        indexes = [models.Index(fields=["company", "role"])]
        verbose_name = "Пользователь"
        verbose_name_plural = "Пользователи"

    @property
    def role_code(self) -> str:
        if self.is_superuser:
            return Role.Code.ADMIN
        return self.role.code if self.role else ""

    def has_revoked_consent(self, purpose: str) -> bool:
        """True only when user explicitly revoked this consent and has no active copy."""
        return (
            self.consents.filter(purpose=purpose, revoked_at__isnull=False).exists()
            and not self.consents.filter(purpose=purpose, revoked_at__isnull=True).exists()
        )

    def __str__(self):
        return f"{self.full_name or self.username} [{self.role_code}]"


class UserOrganization(models.Model):
    """Per-organization membership binding a user to multiple enterprise organizations with distinct roles."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="memberships")
    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="memberships")
    role = models.ForeignKey(Role, on_delete=models.PROTECT, related_name="memberships")
    is_primary = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "user_organizations"
        unique_together = (("user", "company"),)
        indexes = [models.Index(fields=["user", "company"])]
        verbose_name = "Организация пользователя"
        verbose_name_plural = "Организации пользователей"

    def __str__(self):
        return f"{self.user.username} @ {self.company.name_ru} [{self.role.code}]"


class Consent(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="consents")
    purpose = models.CharField(max_length=64)
    doc_version = models.CharField(max_length=16, default="1.0")
    granted_at = models.DateTimeField(auto_now_add=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "consents"
        indexes = [models.Index(fields=["user", "purpose"])]
        verbose_name = "Согласие 152-ФЗ"
        verbose_name_plural = "Согласия 152-ФЗ"

    def __str__(self):
        return f"{self.user.username}: {self.purpose} v{self.doc_version}"


class Device(models.Model):
    """Mobile client device registry for React Native push notifications & offline sync."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="devices")
    platform = models.CharField(max_length=16, default="android")
    os_version = models.CharField(max_length=32, blank=True)
    app_version = models.CharField(max_length=24, default="1.0.0")
    push_token = models.CharField(max_length=255, unique=True, null=True, blank=True)
    last_seen_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "devices"
        indexes = [models.Index(fields=["user", "-last_seen_at"])]
        verbose_name = "Мобильное устройство"
        verbose_name_plural = "Мобильные устройства"

    def __str__(self):
        return f"{self.user.username} ({self.platform} {self.app_version})"

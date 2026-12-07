from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User, UserRole


class UserRoleInline(admin.TabularInline):
    model = UserRole
    extra = 0


@admin.register(User)
class UmbraUserAdmin(UserAdmin):
    inlines = [UserRoleInline]

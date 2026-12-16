from django.urls import path
from . import views

app_name = "accounts"

urlpatterns = [
    path("login/", views.UserLoginView.as_view(), name="login"),
    path("login/otp/request/", views.WebOtpRequestView.as_view(), name="login_otp_request"),
    path("login/otp/verify/", views.WebOtpVerifyView.as_view(), name="login_otp_verify"),
    path("logout/", views.UserLogoutView.as_view(), name="logout"),
    path("register/", views.CompanyRegisterView.as_view(), name="register"),
    path("profile/", views.ProfileView.as_view(), name="profile"),
    path("company/update/", views.UpdateCompanyProfileView.as_view(), name="update_company"),
    path("password/", views.ChangePasswordView.as_view(), name="change_password"),
    path("consents/<int:pk>/toggle/", views.ToggleConsentView.as_view(), name="toggle_consent"),
    path("devices/<int:pk>/delete/", views.UnbindDeviceView.as_view(), name="unbind_device"),
    path("organizations/switch/", views.SwitchOrganizationView.as_view(), name="switch_organization"),
]

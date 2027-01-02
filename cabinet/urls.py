from django.urls import path

from cabinet import views

urlpatterns = [
    path("login/", views.login_view, name="login"),
    path("register/", views.register_view, name="register"),
    path("invite/setup/", views.invite_setup_view, name="invite_setup"),
    path("invite/<str:token>/", views.invite_view, name="invite"),
    path("team/", views.team_view, name="team"),
    path("team/create/", views.team_create, name="team_create"),
    path("team/<str:username>/reissue/", views.team_reissue, name="team_reissue"),
    path("logout/", views.logout_view, name="logout"),
    path("", views.home, name="home"),
    path("audits/start/", views.start_audit, name="start_audit"),
    path("audits/<str:public_id>/", views.job_progress, name="job_progress"),
    path("audits/<str:public_id>/progress/", views.job_progress_fragment, name="job_progress_fragment"),
    path("audits/<str:public_id>/cancel/", views.cancel_job, name="cancel_job"),
    path("audits/<str:public_id>/summary/", views.job_summary, name="job_summary"),
    path("audits/<str:public_id>/criteria/<str:criterion_id>/", views.criterion_detail, name="criterion_detail"),
    path("audits/<str:public_id>/criteria/<str:criterion_id>/decision/", views.save_decision, name="save_decision"),
    path("audits/<str:public_id>/export/", views.export_report, name="export_report"),
    path("audits/<str:public_id>/etalon/", views.approve_etalon, name="approve_etalon"),
    path("audits/<str:public_id>/snapshots/<str:snapshot_id>/", views.download_snapshot, name="download_snapshot"),
]

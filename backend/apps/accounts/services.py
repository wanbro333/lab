from django.contrib.auth import authenticate


def authenticate_member(request, *, username, password, college_id, research_group_id):
    user = authenticate(request, username=username, password=password)
    if user is None or user.active_research_group_id != research_group_id:
        return None
    if user.research_group.college_id != college_id:
        return None
    return user

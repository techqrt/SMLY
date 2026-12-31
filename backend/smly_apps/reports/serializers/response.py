"""Shapes of the dashboards, for the API schema only."""
from rest_framework import serializers

from smly_apps.system.serializers.response import BackupHealth


class CountsField(serializers.DictField):
    child = serializers.IntegerField()


class FlatCounts(serializers.Serializer):
    total = serializers.IntegerField()
    ownerOccupied = serializers.IntegerField()
    rented = serializers.IntegerField()
    vacant = serializers.IntegerField()


class Operations(serializers.Serializer):
    flats = FlatCounts()
    residents = serializers.IntegerField()
    openComplaints = serializers.IntegerField()
    openWorkOrders = serializers.IntegerField()
    visitorsToday = serializers.IntegerField()
    visitorsWaiting = serializers.IntegerField()
    openIncidents = serializers.IntegerField()
    guardsOnDuty = serializers.IntegerField()
    staff = serializers.IntegerField()
    serviceProviders = serializers.IntegerField()
    bookingsWaiting = serializers.IntegerField()


class SocietyOperations(Operations):
    societyId = serializers.IntegerField()
    name = serializers.CharField()
    timezone = serializers.CharField()
    date = serializers.DateField(help_text="Today where the society is")


class DashboardFund(serializers.Serializer):
    fundId = serializers.IntegerField()
    name = serializers.CharField()
    balance = serializers.CharField()


class DashboardMonth(serializers.Serializer):
    month = serializers.CharField()
    income = serializers.CharField()
    expense = serializers.CharField()


class DashboardThisMonth(serializers.Serializer):
    collections = serializers.CharField()
    otherIncome = serializers.CharField()
    expenses = serializers.CharField()


class CollectionFigures(serializers.Serializer):
    period = serializers.CharField()
    billed = serializers.CharField()
    collected = serializers.CharField()
    percent = serializers.CharField(allow_null=True)


class WaitingExpenses(serializers.Serializer):
    count = serializers.IntegerField()
    amount = serializers.CharField()


class Money(serializers.Serializer):
    currency = serializers.CharField()
    funds = DashboardFund(many=True)
    totalBalance = serializers.CharField()
    months = DashboardMonth(many=True)
    thisMonth = DashboardThisMonth()
    collection = CollectionFigures()
    outstandingDues = serializers.CharField()
    overdueDues = serializers.CharField()
    unappliedOnline = serializers.CharField()
    pendingApproval = WaitingExpenses()


class SocietyMoney(Money):
    societyId = serializers.IntegerField()
    name = serializers.CharField()
    timezone = serializers.CharField()
    date = serializers.DateField(help_text="Today where the society is")


class Management(Operations):
    money = Money()


class SocietyDashboard(Management):
    societyId = serializers.IntegerField()
    name = serializers.CharField()
    timezone = serializers.CharField()
    date = serializers.DateField(help_text="Today where the society is")


class SocietyStatistics(serializers.Serializer):
    societyId = serializers.IntegerField()
    name = serializers.CharField()
    timezone = serializers.CharField()
    date = serializers.DateField(help_text="Today where the society is")
    flats = FlatCounts()
    residentsByRelation = CountsField()
    complaintsByStatus = CountsField()
    workOrdersByStatus = CountsField()
    recentDays = serializers.IntegerField()
    visitorsByStatus = CountsField()
    bookingsByStatus = CountsField()


class CurrencyTotal(serializers.Serializer):
    currency = serializers.CharField()
    totalBalance = serializers.CharField()
    outstandingDues = serializers.CharField()
    overdueDues = serializers.CharField()
    collections = serializers.CharField()
    expenses = serializers.CharField()


class SocietyNumbers(serializers.Serializer):
    active = serializers.IntegerField()
    inactive = serializers.IntegerField()


class OrganizationDashboard(serializers.Serializer):
    societies = SocietyNumbers()
    totals = Operations(help_text="Empty when there is no society yet")
    money = CurrencyTotal(many=True)
    backup = BackupHealth()


class OrganizationMoney(serializers.Serializer):
    totals = CurrencyTotal(many=True)
    societies = SocietyMoney(many=True)


class OrganizationOperations(serializers.Serializer):
    societies = SocietyOperations(many=True)


class HomeFlat(serializers.Serializer):
    flatId = serializers.IntegerField()
    number = serializers.CharField()
    relation = serializers.CharField()


class HomeDues(serializers.Serializer):
    total = serializers.CharField()
    bills = serializers.IntegerField()
    nextDueDate = serializers.DateField(allow_null=True)


class HomeVisitor(serializers.Serializer):
    visitId = serializers.IntegerField()
    flat = serializers.CharField()
    name = serializers.CharField()
    status = serializers.CharField()
    createdAt = serializers.DateTimeField()


class HomeComplaint(serializers.Serializer):
    complaintId = serializers.IntegerField()
    title = serializers.CharField()
    status = serializers.CharField()


class HomeComplaints(serializers.Serializer):
    count = serializers.IntegerField()
    latest = HomeComplaint(many=True)


class HomeAnnouncement(serializers.Serializer):
    postId = serializers.IntegerField()
    title = serializers.CharField()
    pinned = serializers.BooleanField()


class Home(serializers.Serializer):
    flats = HomeFlat(many=True)
    dues = HomeDues()
    recentVisitors = HomeVisitor(many=True)
    openComplaints = HomeComplaints()
    announcements = HomeAnnouncement(many=True)


class GateFigures(serializers.Serializer):
    visitorsWaiting = serializers.IntegerField()
    openIncidents = serializers.IntegerField()


class AssignedWork(serializers.Serializer):
    openComplaints = serializers.IntegerField()
    openWorkOrders = serializers.IntegerField()


class MySociety(serializers.Serializer):
    societyId = serializers.IntegerField()
    name = serializers.CharField()
    management = Management(required=False)
    home = Home(required=False)
    gate = GateFigures(required=False)
    work = AssignedWork(required=False)


class MyDashboard(serializers.Serializer):
    societies = MySociety(many=True)


class ReportColumn(serializers.Serializer):
    key = serializers.CharField()
    heading = serializers.CharField()


class ReportFigure(serializers.Serializer):
    key = serializers.CharField()
    label = serializers.CharField()
    value = serializers.JSONField(help_text="Text, or a whole number for counts")


class ReportPage(serializers.Serializer):
    title = serializers.CharField()
    societyId = serializers.IntegerField(required=False)
    currency = serializers.CharField(required=False)
    fromDate = serializers.DateField(allow_null=True)
    toDate = serializers.DateField(allow_null=True)
    columns = ReportColumn(many=True)
    summary = ReportFigure(many=True)
    data = serializers.ListField(child=serializers.DictField(), help_text="One object per row, keyed by column")
    presentPage = serializers.IntegerField()
    totalPage = serializers.IntegerField()
    totalCount = serializers.IntegerField()
    nextPageUrl = serializers.URLField(required=False)
    previousPageUrl = serializers.URLField(required=False)

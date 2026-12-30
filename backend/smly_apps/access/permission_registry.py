"""Every permission the code checks. A module adds its codes here and seeds them in a migration."""

ORGANIZATION = "organization"
SOCIETY = "society"


class Perm:
    organization_view = "organization.view"
    organization_manage = "organization.manage"
    society_create = "society.create"
    society_manage = "society.manage"
    society_deactivate = "society.deactivate"
    society_update_contact = "society.update_contact"
    society_settings_manage = "society_settings.manage"
    admin_manage = "admin.manage"
    role_view = "role.view"
    role_manage = "role.manage"
    unit_view = "unit.view"
    unit_manage = "unit.manage"
    resident_view = "resident.view"
    resident_manage = "resident.manage"
    security_view = "security.view"
    security_manage = "security.manage"
    security_duty = "security.duty"
    staff_view = "staff.view"
    visitor_view = "visitor.view"
    visitor_register = "visitor.register"
    visitor_manage = "visitor.manage"
    staff_manage = "staff.manage"
    provider_view = "provider.view"
    provider_manage = "provider.manage"
    complaint_view = "complaint.view"
    complaint_manage = "complaint.manage"
    work_view = "work.view"
    work_manage = "work.manage"
    work_approve = "work.approve"
    notification_manage = "notification.manage"
    notification_broadcast = "notification.broadcast"
    notification_emergency = "notification.emergency"
    community_view = "community.view"
    community_manage = "community.manage"
    document_view = "document.view"
    document_manage = "document.manage"
    amenity_view = "amenity.view"
    amenity_manage = "amenity.manage"
    parking_view = "parking.view"
    parking_manage = "parking.manage"
    asset_view = "asset.view"
    asset_manage = "asset.manage"
    asset_record = "asset.record"
    report_view = "report.view"
    audit_view = "audit.view"
    directory_manage = "directory.manage"
    attendance_manage = "attendance.manage"
    attendance_record = "attendance.record"
    meeting_manage = "meeting.manage"
    chat_moderate = "chat.moderate"
    user_view = "user.view"
    user_edit = "user.edit"
    user_manage = "user.manage"
    finance_view = "finance.view"
    finance_manage = "finance.manage"
    finance_transfer = "finance.transfer"
    maintenance_view = "maintenance.view"
    maintenance_manage = "maintenance.manage"
    maintenance_collect = "maintenance.collect"
    maintenance_adjust = "maintenance.adjust"
    expense_create = "expense.create"
    expense_approve = "expense.approve"
    payment_view = "payment.view"
    payment_refund = "payment.refund"
    payment_reconcile = "payment.reconcile"
    payment_configure = "payment.configure"


# code: (name, module, level)
PERMISSIONS = {
    Perm.organization_view: ("View the organization", "organization", ORGANIZATION),
    Perm.organization_manage: ("Manage the organization and its settings", "organization", ORGANIZATION),
    Perm.society_create: ("Create societies", "society", ORGANIZATION),
    Perm.society_manage: ("Manage every society", "society", ORGANIZATION),
    Perm.society_deactivate: ("Deactivate societies", "society", ORGANIZATION),
    Perm.society_update_contact: ("Edit society address and contacts", "society", SOCIETY),
    Perm.society_settings_manage: ("View and change society settings", "society", SOCIETY),
    Perm.admin_manage: ("Appoint and remove society admins", "access", ORGANIZATION),
    Perm.role_view: ("View roles and permissions", "access", ORGANIZATION),
    Perm.role_manage: ("Create roles and set their permissions", "access", ORGANIZATION),
    Perm.unit_view: ("View buildings, wings, floors and flats", "units", SOCIETY),
    Perm.unit_manage: ("Create, edit and import buildings and flats", "units", SOCIETY),
    Perm.resident_view: ("View residents and occupancy", "residents", SOCIETY),
    Perm.resident_manage: ("Add, move and remove residents", "residents", SOCIETY),
    Perm.security_view: ("View gates, shifts, incidents and handovers", "security", SOCIETY),
    Perm.security_manage: ("Plan shifts and gates, and close incidents", "security", SOCIETY),
    Perm.security_duty: ("Check in to duty and write handovers", "security", SOCIETY),
    Perm.visitor_view: ("View visitors", "visitors", SOCIETY),
    Perm.visitor_register: ("Register visitors and record entry and exit", "visitors", SOCIETY),
    Perm.visitor_manage: ("Open identity documents and see visitor statistics", "visitors", SOCIETY),
    Perm.staff_view: ("View the society's staff", "staff", SOCIETY),
    Perm.staff_manage: ("Add, edit and remove staff", "staff", SOCIETY),
    Perm.provider_view: ("View service providers in full", "providers", SOCIETY),
    Perm.provider_manage: ("Add and manage service providers and their services", "providers", SOCIETY),
    Perm.complaint_view: ("View every complaint", "complaints", SOCIETY),
    Perm.complaint_manage: ("Assign, review and close complaints", "complaints", SOCIETY),
    Perm.work_view: ("View work orders", "work_orders", SOCIETY),
    Perm.work_manage: ("Create, assign and close work orders", "work_orders", SOCIETY),
    Perm.work_approve: ("Approve work orders above the budget limit", "work_orders", SOCIETY),
    Perm.notification_manage: ("Set up the society's senders", "notifications", SOCIETY),
    Perm.notification_broadcast: ("Send messages to residents", "notifications", SOCIETY),
    Perm.notification_emergency: ("Send emergency alerts", "notifications", SOCIETY),
    Perm.community_view: ("View announcements, notices, events and polls", "community", SOCIETY),
    Perm.community_manage: ("Publish announcements, notices, events and polls", "community", SOCIETY),
    Perm.document_view: ("View the society's documents", "documents", SOCIETY),
    Perm.document_manage: ("Upload and manage documents", "documents", SOCIETY),
    Perm.amenity_view: ("View amenities and bookings", "amenities", SOCIETY),
    Perm.amenity_manage: ("Manage amenities and bookings", "amenities", SOCIETY),
    Perm.parking_view: ("View parking slots and who holds them", "parking", SOCIETY),
    Perm.parking_manage: ("Manage parking slots and allocations", "parking", SOCIETY),
    Perm.asset_view: ("View assets and inventory", "assets", SOCIETY),
    Perm.asset_manage: ("Manage assets and inventory", "assets", SOCIETY),
    Perm.asset_record: ("Record upkeep done and stock issued", "assets", SOCIETY),
    Perm.report_view: ("View dashboards and reports", "reports", SOCIETY),
    Perm.audit_view: ("Read audit and sign-in logs", "system", SOCIETY),
    Perm.attendance_manage: ("Manage staff attendance and domestic workers", "attendance", SOCIETY),
    Perm.attendance_record: ("Record entry and exit at the gate", "attendance", SOCIETY),
    Perm.meeting_manage: ("Call meetings and keep their minutes", "meetings", SOCIETY),
    Perm.chat_moderate: ("Moderate the society chat", "chat", SOCIETY),
    Perm.directory_manage: ("Keep the society's emergency contacts", "directory", SOCIETY),
    Perm.user_view: ("View accounts of the society's people", "users", SOCIETY),
    Perm.user_edit: ("Correct names on accounts", "users", SOCIETY),
    Perm.user_manage: ("Create and deactivate accounts", "users", ORGANIZATION),
    Perm.finance_view: ("View funds and the ledger", "finance", SOCIETY),
    Perm.finance_manage: ("Create funds and record opening balances", "finance", SOCIETY),
    Perm.finance_transfer: ("Move money between funds and reverse entries", "finance", SOCIETY),
    Perm.expense_create: ("Record expenses and attach bills", "finance", SOCIETY),
    Perm.expense_approve: ("Approve, reject and cancel expenses", "finance", SOCIETY),
    Perm.maintenance_view: ("View plans, bills and payments", "maintenance", SOCIETY),
    Perm.maintenance_manage: ("Set up charges and make bills", "maintenance", SOCIETY),
    Perm.maintenance_collect: ("Record and reverse bill payments", "maintenance", SOCIETY),
    Perm.maintenance_adjust: ("Adjust and cancel bills", "maintenance", SOCIETY),
    Perm.payment_view: ("View online payments and refunds", "payments", SOCIETY),
    Perm.payment_refund: ("Refund online payments", "payments", SOCIETY),
    Perm.payment_reconcile: ("Match payments against Razorpay", "payments", SOCIETY),
    Perm.payment_configure: ("Enter a society's Razorpay keys", "payments", ORGANIZATION),
}

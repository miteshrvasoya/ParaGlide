"""A made-up company system with 300 screens, 40 questions and 40 actions, and what people
might ask it. TUNED was looked at while writing retrieval.py; UNSEEN was not."""

from airhail_core import protocol

MODULES = """
Sales: Quotations, Sales orders, Sales invoices, Delivery notes, Sales returns, Credit notes, Customers, Customer groups, Price lists, Discount schemes, Sales targets, Commission rules, Salespeople, Territories, Subscriptions
Purchases: Purchase requests, Purchase orders, Purchase invoices, Goods receipts, Purchase returns, Debit notes, Suppliers, Supplier ratings, Supplier contracts, Rate comparisons, Import shipments, Landed costs, Blanket orders, Buyers, Approval matrix
Inventory: Products, Product categories, Stock levels, Stock transfers, Stock adjustments, Warehouses, Bin locations, Batches, Serial numbers, Reorder rules, Stock counts, Expiring stock, Barcode labels, Units of measure, Dead stock
Accounting: Chart of accounts, Journal entries, General ledger, Trial balance, Profit and loss, Balance sheet, Cash flow, Receivables aging, Payables aging, Cost centers, Budgets, Fixed assets, Depreciation, Fiscal years, Period closing
Banking: Bank accounts, Bank reconciliation, Payments received, Payments made, Cheques, Fund transfers, Petty cash, Loans, Standing instructions, Payment gateways, Currency rates, Bank charges, Deposits, Guarantees, Cash counters
Tax: GST summary, GST returns, Tax rates, Withholding tax, E-invoices, E-way bills, Tax payments, Input credit, HSN codes, Tax exemptions, Tax audit, Filing calendar, Tax notices, Reverse charge, Place of supply
People: Employees, Departments, Designations, Org chart, Onboarding, Exits, Employee documents, Skills, Announcements, Policies, Grievances, Birthdays, Emergency contacts, Dependents, Probation
Attendance: Daily attendance, Shifts, Leave requests, Leave balances, Holidays, Overtime, Work from home, Biometric devices, Late arrivals, Shift swaps, Timesheets, Regularizations, Leave policies, Rosters, Comp offs
Payroll: Salary structures, Payroll runs, Payslips, Salary advances, Bonuses, Reimbursements, Provident fund, Gratuity, Professional tax, Investment declarations, Salary revisions, Final settlements, Payroll calendar, Arrears, Garnishments
Recruitment: Job openings, Candidates, Interviews, Offers, Referrals, Career page, Assessments, Hiring pipeline, Recruiters, Talent pool, Background checks, Job templates, Interview feedback, Agencies, Hiring budget
Manufacturing: Bills of materials, Work orders, Production plans, Machines, Workstations, Routings, Scrap, Downtime, Subcontracting, Material issues, Finished goods, Capacity planning, Production costing, Tooling, Shop floor
Quality: Inspections, Inspection plans, Defects, Corrective actions, Calibration, Certificates, Complaints, Recalls, Audits, Checklists, Supplier audits, Test reports, Nonconformances, Sampling rules, Lab results
Projects: Project list, Tasks, Milestones, Project budgets, Project billing, Resource planning, Risks, Issues, Gantt chart, Change requests, Project templates, Deliverables, Project expenses, Status reports, Kanban board
Support: Tickets, Ticket queues, Service levels, Knowledge base, Canned replies, Customer feedback, Escalations, Service contracts, Warranty claims, Field visits, Technicians, Spare parts, Chat transcripts, Call logs, Support hours
Marketing: Campaigns, Leads, Lead sources, Email templates, Mailing lists, Landing pages, Events, Coupons, Loyalty program, Social posts, Surveys, Brand assets, Ad spend, Web forms, Referral codes
Fleet: Vehicles, Drivers, Trips, Fuel logs, Vehicle maintenance, Insurance policies, Route plans, Toll charges, Accidents, Vehicle permits, Tyres, GPS tracking, Freight bills, Parking, Vehicle inspections
Assets: Asset register, Asset allocation, Asset transfers, Asset maintenance, Asset disposal, Software licenses, IT requests, Asset audit, Leases, Asset warranties, Meter readings, Utilities, Keys and access, Furniture, Asset tags
Expenses: Expense claims, Expense categories, Travel requests, Travel bookings, Corporate cards, Mileage, Per diem rates, Advances, Expense policies, Receipts, Hotel bookings, Expense approvals, Visa requests, Trip reports, Expense limits
Reports: Report center, Scheduled reports, Dashboards, Sales analysis, Purchase analysis, Stock valuation, Margin analysis, Employee turnover, Attendance summary, Payroll cost, Tax liability, Customer statement, Supplier statement, Exceptions, Data exports
Settings: Company profile, Branches, Users, Roles and permissions, Number series, Print formats, Email settings, Integrations, API keys, Backups, Audit log, Workflows, Custom fields, Notifications, Language and region
"""
KEYWORDS = {"Sales invoices": ["bills"], "Suppliers": ["vendors"], "Receivables aging": ["outstanding", "who owes us"],
            "Tickets": ["cases"], "Employees": ["staff"]}


def camel(title: str) -> str:
    first, *rest = title.replace("-", " ").split()
    return first.lower() + "".join(w.capitalize() for w in rest)


def manifest() -> dict:
    dates = {"from": "date", "to": "date"}
    screens, queries, actions = [], [], []
    for line in MODULES.strip().splitlines():
        group, titles = line.split(": ")
        for i, title in enumerate(titles.split(", ")):
            item = {"id": camel(title), "title": title, "group": group, "keywords": KEYWORDS.get(title, []),
                    "params": {**dates, "status": {"type": "enum", "enum": ["open", "closed", "pending"]}}
                    if i < 5 else {}}
            screens.append(item)
            if i < 2:
                queries.append({"id": f"count{camel(title)[0].upper()}{camel(title)[1:]}",
                                "title": f"Number of {title.lower()}", "params": dates})
                actions.append({"id": f"approve{camel(title)[0].upper()}{camel(title)[1:]}",
                                "title": f"Approve {title.lower()}", "risk": "confirm",
                                "params": {"id": {"type": "id", "required": True}}})
    return {"app": {"name": "Orbit One", "description": "runs a whole company"}, "screens": screens,
            "queries": queries, "actions": actions, "tasks": [], "search": []}


BIG = protocol.normalize_manifest(manifest())

# (request, screens of which one must be offered)
TUNED = [
    ("open the leave requests waiting for me", "leaveRequests"),
    ("which stock is about to expire", "expiringStock"),
    ("show me the fuel entries of truck 12", "fuelLogs"),
    ("I want to see who came late today", "lateArrivals"),
    ("take me to the place where I set up user permissions", "rolesAndPermissions"),
    ("compare the rates of our vendors", "rateComparisons suppliers"),
    ("reconcile the bank account", "bankReconciliation"),
    ("open the interview schedule and then the candidates", "interviews"),
    ("show machine breakdowns, I mean downtime, after 5 November", "downtime"),
    ("pending warranty claims not older than a month", "warrantyClaims"),
    ("open the qoutations sent before Friday", "quotations"),
    ("show me the payslip of Asha and also her leave balance", "payslips leaveBalances"),
    ("change the email settings", "emailSettings"),
    ("create a new job opening for a driver", "jobOpenings"),
    ("what do our customers say in the feedback", "customerFeedback"),
    ("bills without a delivery note", "salesInvoices deliveryNotes"),
]
UNSEEN = [
    ("which vehicles need maintenance before the end of the month", "vehicleMaintenance"),
    ("show the depreciation of our fixed assets except furniture", "depreciation fixedAssets"),
    ("open the e-way bills which are not closed", "eWayBills"),
    ("I need the profit and loss statement compared with last year", "profitAndLoss"),
    ("who is on probation right now", "probation"),
    ("set the reorder level for sugar", "reorderRules"),
    ("open the serial number list and find 88213", "serialNumbers"),
    ("show travel bookings that cost more than 20000", "travelBookings"),
    ("any customer complaints since Monday that are still open", "complaints"),
    ("add a new holiday on 26 January", "holidays"),
    ("open the calender for tax filing", "filingCalendar"),
    ("software licences that run out before March", "softwareLicenses"),
    ("show the scrap report of machine 4 and the finished goods", "scrap"),
    ("cancel my comp off", "compOffs"),
    ("take me to the audit log, not the asset audit", "auditLog"),
    ("which branch has the most employees", "branches employees"),
    ("print barcodes for the new products", "barcodeLabels"),
    ("employees' provident fund for more than one branch", "providentFund"),
    ("how is the hiring going for the sales manager post", "hiringPipeline"),
    ("update the currency rate of the dollar", "currencyRates"),
]
# No word in common with the screen: only a model can make the link.
OTHER_WORDS = [
    ("which of our folks resigned recently", "exits employeeTurnover"),
    ("how much money do people still have to give us, oldest first", "receivablesAging"),
    ("where do I see what the lorries cost in petrol", "fuelLogs"),
    ("somebody crashed a van, where do I write that down", "accidents"),
    ("मुझे कर्मचारियों की छुट्टियां देखनी हैं और रद्द करनी हैं", "leaveRequests leaveBalances"),
]

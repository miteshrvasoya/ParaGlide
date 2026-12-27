// Made-up data for the pharmacy pilot mock. Same numbers on every load. Every name is fictional.
(function () {
  const rand = Kit.random(20261227);
  const pick = (a) => a[Math.floor(rand() * a.length)];
  const day = 86400000;
  const today = new Date(); today.setHours(0, 0, 0, 0);
  const iso = (d) => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
  const ago = (n) => iso(new Date(today.getTime() - n * day));
  const ahead = (n) => iso(new Date(today.getTime() + n * day));

  const cities = ["Pune", "Mumbai", "Ahmedabad", "Surat", "Nashik", "Nagpur", "Vadodara", "Indore"];
  const named = ["ABC Traders", "ABC Chemist", "Sai Medical Stores", "Lifeline Pharmacy", "Care Plus Clinic", "Wellness Hub",
    "Ravi Shah", "Priya Desai", "Mehta Nursing Home", "City Hospital Pharmacy", "Shree Medicos", "Hari Om Chemist",
    "Green Cross Pharmacy", "Anjali Joshi", "Sunrise Clinic", "Metro Health Store", "Vikram Rao", "Om Sai Pharma",
    "Bright Smile Dental", "Kapoor Medical Hall"];
  const customers = named.map((name, i) => ({ id: `C${101 + i}`, name, city: pick(cities), phone: `98${Math.floor(10000000 + rand() * 89999999)}`,
    type: /Pharmacy|Chemist|Medical|Medicos|Pharma|Store|Hall/.test(name) ? "Retailer" : /Clinic|Hospital|Nursing|Dental/.test(name) ? "Clinic" : "Patient" }));

  const distributors = ["Apex Distributors", "Sunrise Pharma Distributors", "Metro Medico Wholesale", "Greenleaf Healthcare",
    "Northstar Pharma Agencies", "Prime Surgicals", "Unity Drug House", "Coastal Pharma Traders"].map((name, i) => ({
    id: `D${201 + i}`, name, city: pick(cities), gstin: `27ABCDE${1000 + i}F1Z${i % 9}`, license: `DL-${40000 + i * 137}` }));

  const makers = ["Zenith Labs", "Orchid Remedies", "Veda Pharma", "Helix Healthcare", "Nova Biotech"];
  const meds = [
    ["Paracetamol 500mg", "Paracetamol", "OTC"], ["Paracetamol 650mg", "Paracetamol", "OTC"], ["Azithromycin 500mg", "Azithromycin", "H"],
    ["Amoxicillin 250mg", "Amoxicillin", "H"], ["Amoxicillin-Clavulanate 625", "Amoxicillin + Clavulanic acid", "H"],
    ["Cetirizine 10mg", "Cetirizine", "OTC"], ["Pantoprazole 40mg", "Pantoprazole", "H"], ["Metformin 500mg", "Metformin", "H"],
    ["Amlodipine 5mg", "Amlodipine", "H"], ["Atorvastatin 10mg", "Atorvastatin", "H"], ["Losartan 50mg", "Losartan", "H"],
    ["Ibuprofen 400mg", "Ibuprofen", "OTC"], ["Diclofenac gel 30g", "Diclofenac", "OTC"], ["Cough syrup 100ml", "Dextromethorphan", "OTC"],
    ["ORS sachet", "Oral rehydration salts", "OTC"], ["Vitamin D3 60k", "Cholecalciferol", "OTC"], ["Calcium + D3", "Calcium carbonate", "OTC"],
    ["Omeprazole 20mg", "Omeprazole", "H"], ["Levothyroxine 50mcg", "Levothyroxine", "H"], ["Insulin glargine pen", "Insulin glargine", "H"],
    ["Salbutamol inhaler", "Salbutamol", "H"], ["Alprazolam 0.25mg", "Alprazolam", "H1"], ["Tramadol 50mg", "Tramadol", "H1"],
    ["Montelukast 10mg", "Montelukast", "H"], ["Cefixime 200mg", "Cefixime", "H1"], ["Domperidone 10mg", "Domperidone", "H"],
    ["Povidone iodine 100ml", "Povidone iodine", "OTC"], ["Glucose strips (50)", "Glucose test strips", "OTC"], ["Surgical mask (50)", "Mask", "OTC"],
    ["Hand sanitizer 500ml", "Alcohol", "OTC"]].map(([name, salt, schedule], i) => {
    const mrp = Math.round(15 + rand() * 480);
    const stock = Math.floor(rand() * 260);
    return { id: `M${301 + i}`, name, salt, schedule, maker: pick(makers), mrp, stock, reorder: 20 + Math.floor(rand() * 40),
      batch: `B${2400 + i * 7}`, expiry: ahead(Math.floor(15 + rand() * 520)) };
  });
  meds[2].expiry = ahead(21); meds[9].expiry = ahead(34); meds[17].expiry = ahead(8);          // some expire soon
  meds[4].stock = 6; meds[6].stock = 11; meds[19].stock = 3;                                   // some run low

  const sales = [];
  for (let i = 0; i < 400; i++) {
    const d = new Date(today.getTime() - Math.floor(rand() * 200) * day);
    const lines = 1 + Math.floor(rand() * 6);
    let amount = 0;
    for (let j = 0; j < lines; j++) amount += pick(meds).mrp * (1 + Math.floor(rand() * 8));
    const age = (today - d) / day;
    const paid = rand() < (age > 45 ? 0.9 : 0.6);
    sales.push({ number: `SB-${1001 + i}`, customer: pick(customers).name, date: iso(d), lines, amount,
      gst: Math.round(amount * 0.12), status: paid ? "paid" : age > 30 ? "overdue" : "unpaid" });
  }
  sales.sort((a, b) => b.date.localeCompare(a.date));
  // ABC Traders: a customer with a few unpaid bills and a recent one to duplicate.
  sales.push({ number: "SB-1500", customer: "ABC Traders", date: ago(1), lines: 3, amount: 18450, gst: 2214, status: "unpaid" },
    { number: "SB-1499", customer: "ABC Traders", date: ago(12), lines: 2, amount: 9200, gst: 1104, status: "unpaid" },
    { number: "SB-1498", customer: "ABC Traders", date: ago(40), lines: 4, amount: 22100, gst: 2652, status: "overdue" });
  sales.sort((a, b) => b.date.localeCompare(a.date) || b.number.localeCompare(a.number));

  const purchases = [];
  for (let i = 0; i < 160; i++) {
    const d = new Date(today.getTime() - Math.floor(rand() * 200) * day);
    const amount = Math.round(8000 + rand() * 120000);
    const age = (today - d) / day;
    const paid = rand() < (age > 40 ? 0.92 : 0.55);
    purchases.push({ number: `PB-${5001 + i}`, distributor: pick(distributors).name, date: iso(d), amount,
      gst: Math.round(amount * 0.12), status: paid ? "paid" : age > 30 ? "overdue" : "unpaid" });
  }
  purchases.sort((a, b) => b.date.localeCompare(a.date));

  const orders = [];
  for (let i = 0; i < 8; i++) {
    orders.push({ number: `PO-${7001 + i}`, distributor: pick(distributors).name, medicine: pick(meds).name,
      quantity: 10 * (1 + Math.floor(rand() * 10)), date: ago(i * 6), status: i < 2 ? "open" : "received" });
  }
  const users = [
    { name: "Asha Kulkarni", email: "asha@pharmabill.example", role: "Owner" },
    { name: "Dev Malhotra", email: "dev@pharmabill.example", role: "Pharmacist" },
    { name: "Farah Khan", email: "farah@pharmabill.example", role: "Billing clerk" },
  ];
  window.PHARMA = { today, iso, ago, ahead, customers, distributors, meds, sales, purchases, orders, users, reports: [], reminders: [],
    shop: { name: "Demo Pharmacy Pvt Ltd", gstin: "27AAACD1234Z1Z5", city: "Pune", license: "DL-20-1234" } };
})();

// Made-up data for the sample app "Acme Books". Same numbers on every load.
// All company and person names are fictional.

(function () {
  let seed = 20261219;
  const rand = () => {                       // mulberry32
    seed |= 0; seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  const pick = (a) => a[Math.floor(rand() * a.length)];
  const day = 86400000;
  const today = new Date(); today.setHours(0, 0, 0, 0);
  const iso = (d) => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);

  const cities = ["Pune", "Mumbai", "Ahmedabad", "Surat", "Delhi", "Bengaluru", "Jaipur", "Indore"];
  const first = ["Ravi", "Priya", "Amit", "Neha", "Karan", "Sneha", "Vikram", "Anjali", "Rahul", "Pooja",
    "Arjun", "Meera", "Rohan", "Kavya", "Sanjay", "Isha", "Nikhil", "Divya", "Manish", "Riya"];
  const last = ["Shah", "Patel", "Mehta", "Sharma", "Iyer", "Desai", "Joshi", "Rao", "Kapoor", "Nair"];
  const shops = ["Retail", "Stores", "Mart", "Enterprises", "Traders", "& Sons", "Corner", "Bazaar"];

  const customers = [];
  for (let i = 0; i < 40; i++) {
    const person = `${pick(first)} ${pick(last)}`;
    const name = i % 3 === 0 ? `${pick(["Sunrise", "Lotus", "Golden", "Blue Sky", "Shree", "Om", "City", "Royal"])} ${pick(shops)}` : person;
    customers.push({ id: `C${101 + i}`, name, contact: person, city: pick(cities),
      phone: `98${Math.floor(10000000 + rand() * 89999999)}` });
  }
  // A couple of names that make search interesting.
  customers[1].name = "Ravi Shah"; customers[7].name = "Ravi Sharma";

  const suppliers = ["Apex Traders", "Sunrise Distributors", "Metro Wholesale", "Greenleaf Supplies",
    "Northstar Electronics", "Prime Packaging", "Unity Agencies", "Coastal Foods", "Bright Office Co",
    "Pioneer Hardware", "Silverline Imports", "Evergreen Agro"].map((name, i) => ({
    id: `S${201 + i}`, name, city: pick(cities), gstin: `27ABCDE${1000 + i}F1Z${i % 9}` }));

  const catalog = {
    "Office supplies": ["A4 paper ream", "Ball pens (box)", "Stapler", "File folders", "Printer toner", "Sticky notes"],
    "Electronics": ["USB-C cable", "Wireless mouse", "Keyboard", "LED bulb 9W", "Extension board", "Power bank"],
    "Groceries": ["Basmati rice 5kg", "Sunflower oil 1L", "Tea 500g", "Sugar 1kg", "Wheat flour 10kg", "Toor dal 1kg"],
    "Hardware": ["Hammer", "Screwdriver set", "Measuring tape", "Wall plugs (100)", "Paint brush", "Drill bits"],
    "Personal care": ["Hand wash 500ml", "Toothpaste", "Shampoo 340ml", "Soap (pack of 4)", "Face cream", "Sanitizer 1L"],
  };
  const products = [];
  let pid = 301;
  for (const [category, names] of Object.entries(catalog)) {
    for (const name of names) {
      const price = Math.round(40 + rand() * 1400);
      const reorder = 10 + Math.floor(rand() * 30);
      products.push({ id: `P${pid++}`, name, category, price, stock: Math.floor(rand() * 120), reorder });
    }
  }

  const sales = [];
  for (let i = 0; i < 420; i++) {
    const d = new Date(today.getTime() - Math.floor(rand() * 200) * day);
    const lines = 1 + Math.floor(rand() * 5);
    let amount = 0;
    for (let j = 0; j < lines; j++) amount += pick(products).price * (1 + Math.floor(rand() * 6));
    const age = (today - d) / day;
    const paid = rand() < (age > 45 ? 0.9 : 0.6);
    sales.push({ number: `INV-${1001 + i}`, customer: pick(customers).name, date: iso(d), lines,
      amount, gst: Math.round(amount * 0.18), status: paid ? "paid" : age > 30 ? "overdue" : "unpaid" });
  }
  sales.sort((a, b) => b.date.localeCompare(a.date));

  const purchases = [];
  for (let i = 0; i < 180; i++) {
    const d = new Date(today.getTime() - Math.floor(rand() * 200) * day);
    const amount = Math.round(5000 + rand() * 90000);
    const age = (today - d) / day;
    const paid = rand() < (age > 40 ? 0.92 : 0.55);
    purchases.push({ number: `PI-${5001 + i}`, supplier: pick(suppliers).name, date: iso(d), amount,
      gst: Math.round(amount * 0.18), status: paid ? "paid" : age > 30 ? "overdue" : "unpaid" });
  }
  purchases.sort((a, b) => b.date.localeCompare(a.date));

  const orders = [];
  for (let i = 0; i < 8; i++) {
    const p = pick(products);
    orders.push({ number: `PO-${7001 + i}`, supplier: pick(suppliers).name, product: p.name,
      quantity: 10 * (1 + Math.floor(rand() * 10)), date: iso(new Date(today.getTime() - i * 6 * day)),
      status: i < 2 ? "open" : "received" });
  }

  const users = [
    { name: "Asha Kulkarni", email: "asha@acme.example", role: "Owner" },
    { name: "Dev Malhotra", email: "dev@acme.example", role: "Accountant" },
    { name: "Farah Khan", email: "farah@acme.example", role: "Store manager" },
  ];

  window.ACME = { today, iso, customers, suppliers, products, sales, purchases, orders, users, reports: [],
    company: { name: "Acme Books Demo Pvt Ltd", gstin: "27AAACA1234Z1Z5", city: "Pune" } };
})();

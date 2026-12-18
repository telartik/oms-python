const form = document.getElementById("checkout-form");
const resultBox = document.getElementById("result");

form.addEventListener("submit", async (event) => {
  event.preventDefault();

  const payload = {
    customer_name: document.getElementById("customer-name").value.trim(),
    balance: Number(document.getElementById("balance").value),
    product_type: document.getElementById("product-type").value,
    destination: document.getElementById("destination").value,
  };

  resultBox.textContent = "Відправляємо запит на сервер...";

  try {
    const response = await fetch("/api/checkout", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });

    const data = await response.json();
    resultBox.textContent = JSON.stringify(data, null, 2);
  } catch (err) {
    resultBox.textContent = `Помилка з'єднання: ${err}`;
  }
});

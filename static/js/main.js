document.addEventListener("DOMContentLoaded", () => {
  const form = document.getElementById("predictionForm");
  const statusText = document.getElementById("statusText");
  const predictBtn = document.getElementById("predictBtn");

  // Auto-fill today's date
  const dateInput = document.getElementById("date");
  if (dateInput && !dateInput.value) {
    const today = new Date();
    dateInput.value = today.toISOString().slice(0, 10);
  }

  form.addEventListener("submit", async (e) => {
    e.preventDefault();

    statusText.textContent = "Running prediction and optimization...";
    predictBtn.disabled = true;

    const payload = {
      date: document.getElementById("date").value,
      opd: document.getElementById("opd").value,
      current_er: document.getElementById("current_er").value,
      current_inpatients: document.getElementById("current_inpatients").value,
      season: document.getElementById("season").value,
      staff_level: document.getElementById("staff_level").value,
    };

    try {
      const res = await fetch("/api/predict", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify(payload),
      });

      if (!res.ok) {
        throw new Error("Server error: " + res.status);
      }

      const data = await res.json();
      updateUI(data);
      statusText.textContent = "Prediction updated successfully.";
    } catch (err) {
      console.error(err);
      statusText.textContent =
        "Failed to run prediction. Please check console/logs.";
    } finally {
      predictBtn.disabled = false;
    }
  });

  function setRiskTag(element, label, level) {
    element.textContent = `${label}: ${level}`;
    element.setAttribute("data-level", level);
  }

  function updateUI(data) {
    if (!data || !data.predictions || !data.beds) return;

    const preds = data.predictions;
    const beds = data.beds;
    const alloc = beds.allocation || {};

    // Metrics
    document.getElementById("erValue").textContent =
      preds.predicted_er_next_24h;
    document.getElementById("inpatientValue").textContent =
      preds.predicted_inpatients_next_24h;
    document.getElementById("bedOccValue").textContent =
      preds.bed_occupancy_percent + "%";

    const erRiskEl = document.getElementById("erRisk");
    const bedRiskEl = document.getElementById("bedRisk");

    setRiskTag(erRiskEl, "Risk", preds.er_risk_level);
    setRiskTag(bedRiskEl, "Risk", preds.bed_risk_level);

    // Bed summary
    document.getElementById("totalBeds").textContent = beds.total_beds;
    document.getElementById("occupiedBeds").textContent =
      beds.predicted_occupied;
    document.getElementById("freeBeds").textContent = beds.predicted_free;
    document.getElementById("totalShortage").textContent =
      beds.total_shortage || 0;

    // Department-level shortages
    document.getElementById("icuShortage").textContent =
      alloc.icu_shortage ?? "0";
    document.getElementById("generalShortage").textContent =
      alloc.general_shortage ?? "0";
    document.getElementById("maternityShortage").textContent =
      alloc.maternity_shortage ?? "0";

    // Allocation cards
    document.getElementById("icuCap").textContent =
      alloc.icu_capacity ?? "–";
    document.getElementById("icuDemand").textContent =
      alloc.icu_demand ?? "–";

    document.getElementById("generalCap").textContent =
      alloc.general_capacity ?? "–";
    document.getElementById("generalDemand").textContent =
      alloc.general_demand ?? "–";

    document.getElementById("maternityCap").textContent =
      alloc.maternity_capacity ?? "–";
    document.getElementById("maternityDemand").textContent =
      alloc.maternity_demand ?? "–";

    // Suggestions
    const suggestionsList = document.getElementById("suggestionsList");
    suggestionsList.innerHTML = "";

    if (Array.isArray(data.suggestions) && data.suggestions.length > 0) {
      data.suggestions.forEach((s) => {
        const li = document.createElement("li");
        li.textContent = s;
        suggestionsList.appendChild(li);
      });
    } else {
      const li = document.createElement("li");
      li.textContent = "No critical actions required.";
      suggestionsList.appendChild(li);
    }
  }
});

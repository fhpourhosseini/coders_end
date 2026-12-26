# Feuerprobe 
## (Training project from further education course "Data engineering and AI development, Vienna 2026")

The goal of this project is to predict probability of wildfire in the region based on last two weeks daily weather observations. LSTM was trained on historical daily weather observations and wildfire cases registered from period of 2002 to 2026 in this country.

### Usage Guide

Welcome to our project **Trial-by-fire (TBF)** (**Feuerprobe (DE)**) repository. This guide will help you navigate and utilize the Python scripts we've provided to explore the world of our work.

---

## Quick Roadmap

1. **Clone this Repository**
2. **Download those Datasets**
3. **Install Dependencies**
4. **Run & Visualize**

---

## General Setup:

Get your environment ready by copying '.env.example' into your own local '.env'-file. Please set your values ​​for all parameters in the example list, including ports.

### Step 1: Clone the Repository
Open your terminal or command prompt and run this command:

```bash
git clone https://github.com/fhpourhosseini/coders_end.git
cd coders_end
```

### Step 2: Download the **Wildfires_training_DB** Dataset
* Make sure you have downloaded the actual **`Wildfires_training_DB`** dataset.
* Keep the `<OUR_LABELS>` files in a readily accessible location.
* **Important:** You'll need to point our scripts to the specific object `<OUR_LABELS>` files you want to `<visualize>`.

---

## Data Structure

Each `<OUR_LABELS>` file is a piece of information, organized into a structured variable containing:
* `<TO-DO>`

---

## Python Power-Up

Our Python scripts are located in the `<directory-name>` directory. Get ready to import and explore!

### Step 1: Set Up Your Python Playground
Use a virtual environment to keep your project dependencies clean and tidy.

```bash
# Navigate into <directory-name> directory
cd <directory-name>

# Create a virtual environment
python -m venv venv

# Activate your new environment!
# On macOS/Linux:
source venv/bin/activate

# On Windows:
.\venv\Scripts\activate
```
*You'll see `(venv)` appear in your terminal prompt, indicating your environment is active.*

### Step 2: Install Essential Libraries
Use the provided `requirements.txt` file which contains everything you need.

```text
# <directory-name>/requirements.txt
numpy
scipy
<TBC>
```

With your virtual environment active, simply run:
```bash
pip install -r requirements.txt
```

**Ready.**

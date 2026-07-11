# creating folder
mkdir -p data/noisy_data
mkdir -p data/true_data
mkdir -p app
mkdir -p app/ingestion/chunking
mkdir -p app/ingestion/loaders
mkdir -p app/services/retrival

# create file
touch requirements.txt
touch .env
touch app/__init__.py
touch app/config.py
# for data ingestion
touch app/ingestion/__init__.py
touch app/ingestion/processor.py


touch app/ingestion/loaders/__init__.py
touch app/ingestion/loaders/html.py
touch app/ingestion/loaders/pdf.py
touch app/ingestion/loaders/office.py
touch app/ingestion/loaders/text.py

touch app/ingestion/chunking/__init__.py
touch app/ingestion/chunking/splitter.py

touch app/services/__init__.py
touch app/services/retrival/__init__.py
touch app/services/retrival/embedding.py

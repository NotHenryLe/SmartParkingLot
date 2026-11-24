def pytest_configure(config):
    config.addinivalue_line("markers", "gpu: needs the CUDA GPU")
    config.addinivalue_line("markers", "models: needs trained model files or downloaded data")

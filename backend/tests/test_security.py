from app.core.security import encrypt_token, decrypt_token

original_token = "test_token_123"

encrypted_token = encrypt_token(original_token)
decrypted_token = decrypt_token(encrypted_token)

print("Original:", original_token)
print("Encrypted:", encrypted_token)
print("Decrypted:", decrypted_token)

assert original_token == decrypted_token
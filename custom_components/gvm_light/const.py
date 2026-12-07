"""Constants for the GVM Light integration."""

DOMAIN = "gvm_light"

CONF_DEVICE_TYPE = "device_type"

# Close the Bluetooth connection when the light has not been used for this long,
# so the adapter's connection slot is free for other devices.
IDLE_DISCONNECT_SECONDS = 60

# The longest a command may take, connecting included. Connecting through a busy
# adapter (a Raspberry Pi shares one radio between Wi-Fi and Bluetooth) can take
# several retries.
COMMAND_TIMEOUT_SECONDS = 60

# A short gap between packets; the light drops packets that arrive back to back.
PACKET_GAP_SECONDS = 0.03

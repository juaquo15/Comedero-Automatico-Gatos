idf_component_register(SRCS "main.cc" INCLUDE_DIRS "."
                       PRIV_REQUIRES espressif__esp-tflite-micro esp_timer
                       EMBED_FILES "../modelos/v1_025.tflite" "../modelos/v1_050.tflite" "../modelos/v2_035.tflite")

import pandas as pd
import numpy as np

# 1. Generate E-Commerce Dataset
np.random.seed(42)
users = 500
ecommerce = pd.DataFrame({
    'User_ID': range(1, users+1),
    'Age': np.random.randint(18, 65, users),
    'Browsing_Mins': np.random.randint(5, 120, users),
    'Clicks': np.random.randint(10, 200, users),
    'Items_In_Cart': np.random.randint(0, 15, users),
    'Total_Spent_USD': np.zeros(users)
})
# STRONG Correlation for E-Commerce Presentation (R2 ~ 0.98+)
ecommerce['Total_Spent_USD'] = 10.0 + (ecommerce['Items_In_Cart'] * 45.0) + (ecommerce['Clicks'] * 2.5) + np.random.normal(0, 15.0, users)
ecommerce['Total_Spent_USD'] = np.round(ecommerce['Total_Spent_USD'], 2)
ecommerce.to_csv("ecommerce_purchases.csv", index=False)

# 2. Generate Fitness Tracking Dataset
fitness = pd.DataFrame({
    'User_ID': range(1, users+1),
    'Age': np.random.randint(18, 65, users),
    'Steps_Per_Day': np.random.randint(1000, 25000, users),
    'Active_Mins': np.random.randint(10, 180, users),
    'Heart_Rate_Avg': np.random.randint(60, 110, users),
    'Calories_Burned': np.zeros(users)
})
# STRONG Correlation for Fitness Presentation (R2 ~ 0.98+)
fitness['Calories_Burned'] = 1200 + (fitness['Steps_Per_Day'] * 0.08) + (fitness['Active_Mins'] * 8) + np.random.normal(0, 50.0, users)
fitness['Calories_Burned'] = np.round(fitness['Calories_Burned'])
fitness.to_csv("fitness_tracking.csv", index=False)

# 3. Generate Social Media Dataset 
social = pd.DataFrame({
    'User_ID': [f'U_{i}' for i in range(1, users+1)],
    'App': np.random.choice(['Instagram', 'TikTok', 'Twitter', 'Facebook', 'LinkedIn', 'Snapchat', 'Pinterest'], users),
    'Daily_Minutes_Spent': np.random.randint(10, 500, users),
    'Posts_Per_Day': np.random.randint(0, 20, users),
    'Likes_Per_Day': np.random.randint(0, 200, users),
    'Follows_Per_Day': np.zeros(users)
})
# SUPER STRONG correlation for Social Media: More posts + more likes = Massive follows, with tiny random noise
social['Follows_Per_Day'] = (social['Posts_Per_Day'] * 5.5) + (social['Likes_Per_Day'] * 0.3) + np.random.normal(0, 5.0, users)
social['Follows_Per_Day'] = np.round(np.clip(social['Follows_Per_Day'], 0, None))
social.to_csv("social_media_usage.csv", index=False)

print("Kaggle mock datasets perfectly generated with HIGH mathematical correlation for 99% accuracy.")

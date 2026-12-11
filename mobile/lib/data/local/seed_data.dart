class SeedData {
  SeedData._();

  static const List<Map<String, Object>> categories = [
    {
      'name': 'Snídaně',
      'nameNormalized': 'snidane',
      'color': '#f59e0b',
      'icon': '🌅',
      'sortOrder': 1,
    },
    {
      'name': 'Oběd',
      'nameNormalized': 'obed',
      'color': '#10b981',
      'icon': '☀️',
      'sortOrder': 2,
    },
    {
      'name': 'Večeře',
      'nameNormalized': 'vecere',
      'color': '#6366f1',
      'icon': '🌙',
      'sortOrder': 3,
    },
    {
      'name': 'Svačina',
      'nameNormalized': 'svacina',
      'color': '#f97316',
      'icon': '🍎',
      'sortOrder': 4,
    },
    {
      'name': 'Nápoj',
      'nameNormalized': 'napoj',
      'color': '#0ea5e9',
      'icon': '🥤',
      'sortOrder': 5,
    },
    {
      'name': 'Rychlé CU',
      'nameNormalized': 'rychle cu',
      'color': '#ef4444',
      'icon': '🎯',
      'sortOrder': 6,
    },
  ];

  static const List<Map<String, Object>> meals = [
    {
      'name': 'Ovesná kaše',
      'category': 'Snídaně',
      'defaultPortionUnit': 'porce',
      'defaultPortionValue': 1.0,
    },
    {
      'name': 'Chléb s máslem',
      'category': 'Snídaně',
      'defaultPortionUnit': 'krajíce',
      'defaultPortionValue': 2.0,
    },
    {
      'name': 'Kuře + rýže',
      'category': 'Oběd',
      'defaultPortionUnit': 'porce',
      'defaultPortionValue': 1.0,
    },
    {
      'name': 'Těstoviny bolognese',
      'category': 'Oběd',
      'defaultPortionUnit': 'porce',
      'defaultPortionValue': 1.0,
    },
    {
      'name': 'Polévka',
      'category': 'Oběd',
      'defaultPortionUnit': 'porce',
      'defaultPortionValue': 1.0,
    },
    {
      'name': 'Pizza',
      'category': 'Večeře',
      'defaultPortionUnit': 'krajíce',
      'defaultPortionValue': 2.0,
    },
    {
      'name': 'Dextro Energy',
      'category': 'Rychlé CU',
      'defaultPortionUnit': 'tablety',
      'defaultPortionValue': 3.0,
    },
    {
      'name': 'Džus',
      'category': 'Nápoj',
      'defaultPortionUnit': 'ml',
      'defaultPortionValue': 200.0,
    },
    {
      'name': 'Jablko',
      'category': 'Svačina',
      'defaultPortionUnit': 'ks',
      'defaultPortionValue': 1.0,
    },
    {
      'name': 'Banán',
      'category': 'Svačina',
      'defaultPortionUnit': 'ks',
      'defaultPortionValue': 1.0,
    },
  ];
}
